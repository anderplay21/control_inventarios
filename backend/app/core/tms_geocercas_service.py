"""Servicio espacial de trazados y geocercas en corredor del TMS (PostGIS).

Todas las geometrías se almacenan en WGS84 (`EPSG:4326`) y toda operación métrica
(buffers, longitudes, áreas, simplificación) se ejecuta transformando a
`EPSG:9377` (MAGNA-SIRGAS / Origen Nacional de Colombia).

Diseño de tablas (por esquema de empresa, creadas de forma idempotente en
`_migrar_esquema` cuando PostGIS está disponible en `ext_postgis`):
  - `tms_ruta_trazado`: versiones inmutables (`BORRADOR`, `APROBADA`, `ARCHIVADA`)
  - `tms_geocerca_corredor`: polígono unificado + simplificado + área del corredor
  - `tms_tramo_corredor`: tramos del trazado con ancho/velocidad/tipo propios
  - `tms_zona_ruta`: polígonos/círculos de origen, destino, paradas, zonas prohibidas
"""
from __future__ import annotations

import json
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape as xml_escape

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

ANCHO_MIN_M = 30.0
ANCHO_MAX_M = 2000.0
ANCHO_DEFECTO_M = 150.0
SIMPLIFICACION_M = 15.0
TRAMO_OBJETIVO_M = 5000.0
MAX_TRAMOS = 400

ESTADOS_TRAZADO = ("BORRADOR", "APROBADA", "ARCHIVADA")
TIPOS_ZONA_TRAMO = ("URBANO", "CARRETERA", "PEAJE", "CRITICO", "PARADA_AUTORIZADA")
TIPOS_ZONA_RUTA = ("ORIGEN", "DESTINO", "PARADA_AUTORIZADA", "ZONA_PROHIBIDA", "PEAJE")

# Definición oficial IGAC / EPSG:9377 (MAGNA-SIRGAS 2018 / Origen-Nacional).
# Algunas imágenes `postgis/postgis:16-3.4-alpine` no traen 9377 precargado en
# `spatial_ref_sys`; lo insertamos de forma idempotente al preparar PostGIS.
EPSG_9377_SRTEXT = (
    'PROJCS["MAGNA-SIRGAS 2018 / Origen-Nacional",'
    'GEOGCS["MAGNA-SIRGAS 2018",'
    'DATUM["Marco_Geocentrico_Nacional_de_Referencia_2018",'
    'SPHEROID["GRS 1980",6378137,298.257222101]],'
    'PRIMEM["Greenwich",0],UNIT["degree",0.0174532925199433]],'
    'PROJECTION["Transverse_Mercator"],'
    'PARAMETER["latitude_of_origin",4],'
    'PARAMETER["central_meridian",-73],'
    'PARAMETER["scale_factor",0.9992],'
    'PARAMETER["false_easting",5000000],'
    'PARAMETER["false_northing",2000000],'
    'UNIT["metre",1],AUTHORITY["EPSG","9377"]]'
)
EPSG_9377_PROJ4 = (
    "+proj=tmerc +lat_0=4 +lon_0=-73 +k=0.9992 +x_0=5000000 +y_0=2000000 "
    "+ellps=GRS80 +towgs84=0,0,0,0,0,0,0 +units=m +no_defs +type=crs"
)


async def asegurar_srid_9377(conn: AsyncConnection, ext_schema: str = "ext_postgis") -> None:
    """Garantiza que EPSG:9377 exista en `spatial_ref_sys` del esquema PostGIS."""
    await conn.execute(
        text(f"""
            INSERT INTO "{ext_schema}".spatial_ref_sys (srid, auth_name, auth_srid, srtext, proj4text)
            VALUES (9377, 'EPSG', 9377, :srtext, :proj4)
            ON CONFLICT (srid) DO NOTHING
        """),
        {"srtext": EPSG_9377_SRTEXT, "proj4": EPSG_9377_PROJ4},
    )


class ErrorGeocerca(Exception):
    """Error de dominio en operaciones de trazado/geocerca."""

    def __init__(self, mensaje: str, status_code: int = 400):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.status_code = status_code


async def asegurar_tablas_geocercas(conn: AsyncConnection) -> None:
    """Crea de forma idempotente las columnas y tablas espaciales de TMS geocercas.

    Debe ejecutarse con `search_path` apuntando a `"{esquema}", "ext_postgis"`.
    """
    # Columnas escalares en tablas TMS existentes (seguro incluso sin PostGIS).
    for sql in (
        "ALTER TABLE IF EXISTS tms_ruta ADD COLUMN IF NOT EXISTS origen_lat DOUBLE PRECISION",
        "ALTER TABLE IF EXISTS tms_ruta ADD COLUMN IF NOT EXISTS origen_lng DOUBLE PRECISION",
        "ALTER TABLE IF EXISTS tms_ruta ADD COLUMN IF NOT EXISTS destino_lat DOUBLE PRECISION",
        "ALTER TABLE IF EXISTS tms_ruta ADD COLUMN IF NOT EXISTS destino_lng DOUBLE PRECISION",
        "ALTER TABLE IF EXISTS tms_ruta ADD COLUMN IF NOT EXISTS trazado_activo_id INTEGER",
        "ALTER TABLE IF EXISTS tms_viaje ADD COLUMN IF NOT EXISTS ruta_id INTEGER REFERENCES tms_ruta(id)",
        "ALTER TABLE IF EXISTS tms_viaje ADD COLUMN IF NOT EXISTS ruta_trazado_id INTEGER",
    ):
        await conn.execute(text(sql))

    # Tablas espaciales PostGIS
    await conn.execute(text("""
        CREATE TABLE IF NOT EXISTS tms_ruta_trazado (
            id              SERIAL PRIMARY KEY,
            ruta_id         INTEGER NOT NULL REFERENCES tms_ruta(id) ON DELETE CASCADE,
            version         INTEGER NOT NULL,
            estado          VARCHAR(20) NOT NULL DEFAULT 'BORRADOR',
            geom            geometry(LineString, 4326) NOT NULL,
            distancia_m     DOUBLE PRECISION NOT NULL DEFAULT 0,
            duracion_s      INTEGER NOT NULL DEFAULT 0,
            perfil_vehiculo JSONB NOT NULL DEFAULT '{}'::jsonb,
            waypoints       JSONB NOT NULL DEFAULT '[]'::jsonb,
            fuente          VARCHAR(20) NOT NULL DEFAULT 'VALHALLA',
            notas           TEXT,
            creado_por_id   INTEGER REFERENCES usuarios(id),
            aprobado_por_id INTEGER REFERENCES usuarios(id),
            aprobado_en     TIMESTAMPTZ,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_tms_ruta_trazado_ver UNIQUE (ruta_id, version)
        )
    """))
    await conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_tms_ruta_trazado_ruta ON tms_ruta_trazado (ruta_id, estado)"
    ))
    await conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_tms_ruta_trazado_geom ON tms_ruta_trazado USING GIST (geom)"
    ))

    await conn.execute(text("""
        CREATE TABLE IF NOT EXISTS tms_geocerca_corredor (
            id                    SERIAL PRIMARY KEY,
            trazado_id            INTEGER NOT NULL UNIQUE REFERENCES tms_ruta_trazado(id) ON DELETE CASCADE,
            ancho_defecto_m       DOUBLE PRECISION NOT NULL DEFAULT 150,
            poligono_corredor     geometry(Geometry, 4326) NOT NULL,
            poligono_simplificado geometry(Geometry, 4326) NOT NULL,
            area_km2              DOUBLE PRECISION NOT NULL DEFAULT 0,
            version               INTEGER NOT NULL DEFAULT 1,
            created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at            TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))
    await conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_tms_geocerca_corredor_geom "
        "ON tms_geocerca_corredor USING GIST (poligono_corredor)"
    ))

    await conn.execute(text("""
        CREATE TABLE IF NOT EXISTS tms_tramo_corredor (
            id                SERIAL PRIMARY KEY,
            corredor_id       INTEGER NOT NULL REFERENCES tms_geocerca_corredor(id) ON DELETE CASCADE,
            secuencia         INTEGER NOT NULL,
            km_inicio         DOUBLE PRECISION NOT NULL,
            km_fin            DOUBLE PRECISION NOT NULL,
            ancho_m           DOUBLE PRECISION NOT NULL DEFAULT 150,
            velocidad_max_kmh DOUBLE PRECISION,
            tipo_zona         VARCHAR(30) NOT NULL DEFAULT 'CARRETERA',
            geom_linea        geometry(LineString, 4326) NOT NULL,
            geom_poligono     geometry(Geometry, 4326) NOT NULL,
            CONSTRAINT uq_tms_tramo_corredor_seq UNIQUE (corredor_id, secuencia)
        )
    """))
    await conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_tms_tramo_corredor_poly "
        "ON tms_tramo_corredor USING GIST (geom_poligono)"
    ))

    await conn.execute(text("""
        CREATE TABLE IF NOT EXISTS tms_zona_ruta (
            id                  SERIAL PRIMARY KEY,
            corredor_id         INTEGER NOT NULL REFERENCES tms_geocerca_corredor(id) ON DELETE CASCADE,
            nombre              VARCHAR(150) NOT NULL,
            tipo                VARCHAR(30) NOT NULL,
            geom                geometry(Geometry, 4326) NOT NULL,
            radio_m             DOUBLE PRECISION,
            permanencia_max_min INTEGER,
            created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))
    await conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_tms_zona_ruta_geom ON tms_zona_ruta USING GIST (geom)"
    ))


def validar_ancho_m(ancho_m: float) -> float:
    val = float(ancho_m)
    if not (ANCHO_MIN_M <= val <= ANCHO_MAX_M):
        raise ErrorGeocerca(
            f"El ancho del corredor debe estar entre {int(ANCHO_MIN_M)} y {int(ANCHO_MAX_M)} metros.",
            status_code=422,
        )
    return round(val, 1)


def _validar_linestring_geojson(geojson_linea: Dict[str, Any]) -> str:
    if not isinstance(geojson_linea, dict) or geojson_linea.get("type") != "LineString":
        raise ErrorGeocerca("La geometría del trazado debe ser un GeoJSON LineString.", 422)
    coords = geojson_linea.get("coordinates")
    if not isinstance(coords, list) or len(coords) < 2:
        raise ErrorGeocerca("El trazado debe tener al menos 2 coordenadas.", 422)
    limpias = []
    for pt in coords:
        if not isinstance(pt, (list, tuple)) or len(pt) < 2:
            raise ErrorGeocerca("Coordenada inválida en el trazado.", 422)
        lng, lat = float(pt[0]), float(pt[1])
        if not (-180.0 <= lng <= 180.0 and -90.0 <= lat <= 90.0):
            raise ErrorGeocerca("Coordenadas fuera de rango WGS84.", 422)
        limpias.append([round(lng, 6), round(lat, 6)])
    return json.dumps({"type": "LineString", "coordinates": limpias})


async def _construir_tramos(
    db: AsyncSession,
    corredor_id: int,
    trazado_id: int,
    ancho_defecto_m: float,
    distancia_m: float,
) -> int:
    """Divide la línea del trazado en tramos y construye su buffer en EPSG:9377."""
    n_tramos = max(1, min(MAX_TRAMOS, int(math.ceil(max(distancia_m, 1.0) / TRAMO_OBJETIVO_M))))
    await db.execute(
        text("DELETE FROM tms_tramo_corredor WHERE corredor_id = :cid"),
        {"cid": corredor_id},
    )
    await db.execute(
        text("""
            WITH base AS (
                SELECT geom, ST_Length(ST_Transform(geom, 9377)) AS len_m
                FROM tms_ruta_trazado
                WHERE id = :tid
            ),
            series AS (
                SELECT
                    s AS secuencia,
                    (s - 1)::double precision / :n AS f0,
                    s::double precision / :n AS f1
                FROM generate_series(1, :n) AS s
            ),
            sub AS (
                SELECT
                    series.secuencia,
                    round((series.f0 * base.len_m / 1000.0)::numeric, 3)::double precision AS km_inicio,
                    round((series.f1 * base.len_m / 1000.0)::numeric, 3)::double precision AS km_fin,
                    ST_LineSubstring(base.geom, series.f0, series.f1) AS g_linea
                FROM base, series
            )
            INSERT INTO tms_tramo_corredor (
                corredor_id, secuencia, km_inicio, km_fin, ancho_m,
                velocidad_max_kmh, tipo_zona, geom_linea, geom_poligono
            )
            SELECT
                :cid,
                secuencia,
                km_inicio,
                km_fin,
                :ancho,
                NULL,
                'CARRETERA',
                g_linea,
                ST_MakeValid(
                    ST_Transform(
                        ST_Buffer(ST_Transform(g_linea, 9377), :ancho, 'endcap=round join=round'),
                        4326
                    )
                )
            FROM sub
            WHERE GeometryType(g_linea) = 'LINESTRING'
        """),
        {"cid": corredor_id, "tid": trazado_id, "n": n_tramos, "ancho": ancho_defecto_m},
    )
    return n_tramos


async def _recalcular_poligono_corredor(db: AsyncSession, corredor_id: int) -> None:
    """Reconstruye el polígono unificado y simplificado a partir de los tramos."""
    await db.execute(
        text("""
            WITH unionado AS (
                SELECT ST_MakeValid(ST_UnaryUnion(ST_Collect(geom_poligono))) AS g
                FROM tms_tramo_corredor
                WHERE corredor_id = :cid
            )
            UPDATE tms_geocerca_corredor c
            SET poligono_corredor = u.g,
                poligono_simplificado = ST_MakeValid(
                    ST_Transform(
                        ST_SimplifyPreserveTopology(ST_Transform(u.g, 9377), :tol_m),
                        4326
                    )
                ),
                area_km2 = round((ST_Area(ST_Transform(u.g, 9377)) / 1000000.0)::numeric, 4)::double precision,
                version = c.version + 1,
                updated_at = now()
            FROM unionado u
            WHERE c.id = :cid AND u.g IS NOT NULL
        """),
        {"cid": corredor_id, "tol_m": SIMPLIFICACION_M},
    )


async def crear_trazado_borrador(
    db: AsyncSession,
    *,
    ruta_id: int,
    geojson_linea: Dict[str, Any],
    distancia_m: Optional[float],
    duracion_s: Optional[int],
    perfil_vehiculo: Optional[Dict[str, Any]],
    waypoints: Optional[List[Dict[str, Any]]],
    ancho_defecto_m: float = ANCHO_DEFECTO_M,
    fuente: str = "VALHALLA",
    notas: Optional[str] = None,
    usuario_id: Optional[int] = None,
    zonas: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Crea una nueva versión `BORRADOR` de trazado + corredor + tramos en PostGIS."""
    ancho = validar_ancho_m(ancho_defecto_m)
    linea_json = _validar_linestring_geojson(geojson_linea)

    ver = (await db.execute(
        text("SELECT COALESCE(MAX(version), 0) + 1 FROM tms_ruta_trazado WHERE ruta_id = :rid"),
        {"rid": ruta_id},
    )).scalar_one()

    fila = (await db.execute(
        text("""
            WITH g AS (
                SELECT ST_SetSRID(ST_GeomFromGeoJSON(:linea_json), 4326) AS geom
            )
            INSERT INTO tms_ruta_trazado (
                ruta_id, version, estado, geom, distancia_m, duracion_s,
                perfil_vehiculo, waypoints, fuente, notas, creado_por_id
            )
            SELECT
                :rid, :ver, 'BORRADOR', g.geom,
                COALESCE(:dist_m, round(ST_Length(ST_Transform(g.geom, 9377))::numeric, 1)),
                COALESCE(:dur_s, 0),
                CAST(:perfil AS jsonb),
                CAST(:waypoints AS jsonb),
                :fuente, :notas, :uid
            FROM g
            RETURNING id, distancia_m
        """),
        {
            "rid": ruta_id,
            "ver": ver,
            "linea_json": linea_json,
            "dist_m": float(distancia_m) if distancia_m is not None else None,
            "dur_s": int(duracion_s) if duracion_s is not None else None,
            "perfil": json.dumps(perfil_vehiculo or {}),
            "waypoints": json.dumps(waypoints or []),
            "fuente": (fuente or "VALHALLA")[:20],
            "notas": notas,
            "uid": usuario_id,
        },
    )).one()
    trazado_id, dist_real_m = int(fila[0]), float(fila[1])

    # Insertar corredor inicial directamente desde el buffer de la línea en EPSG:9377
    corredor_id = (await db.execute(
        text("""
            WITH base AS (
                SELECT ST_MakeValid(
                    ST_Transform(
                        ST_Buffer(ST_Transform(geom, 9377), :ancho, 'endcap=round join=round'),
                        4326
                    )
                ) AS poly
                FROM tms_ruta_trazado
                WHERE id = :tid
            )
            INSERT INTO tms_geocerca_corredor (
                trazado_id, ancho_defecto_m, poligono_corredor, poligono_simplificado, area_km2
            )
            SELECT
                :tid, :ancho, poly,
                ST_MakeValid(
                    ST_Transform(
                        ST_SimplifyPreserveTopology(ST_Transform(poly, 9377), :tol_m),
                        4326
                    )
                ),
                round((ST_Area(ST_Transform(poly, 9377)) / 1000000.0)::numeric, 4)::double precision
            FROM base
            RETURNING id
        """),
        {"tid": trazado_id, "ancho": ancho, "tol_m": SIMPLIFICACION_M},
    )).scalar_one()

    await _construir_tramos(db, int(corredor_id), trazado_id, ancho, dist_real_m)

    if zonas:
        await _reemplazar_zonas(db, int(corredor_id), zonas)

    return await obtener_trazado_detalle(db, trazado_id)


async def _reemplazar_zonas(
    db: AsyncSession,
    corredor_id: int,
    zonas: Sequence[Dict[str, Any]],
) -> None:
    await db.execute(text("DELETE FROM tms_zona_ruta WHERE corredor_id = :cid"), {"cid": corredor_id})
    for z in zonas:
        tipo = str(z.get("tipo") or "").upper()
        if tipo not in TIPOS_ZONA_RUTA:
            raise ErrorGeocerca(f"Tipo de zona inválido: {tipo}", 422)
        nombre = str(z.get("nombre") or tipo).strip()[:150]
        perm = z.get("permanencia_max_min")
        if z.get("geojson"):
            gjson = json.dumps(z["geojson"])
            await db.execute(
                text("""
                    INSERT INTO tms_zona_ruta (corredor_id, nombre, tipo, geom, radio_m, permanencia_max_min)
                    VALUES (
                        :cid, :nombre, :tipo,
                        ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(:gjson), 4326)),
                        :radio_m, :perm
                    )
                """),
                {
                    "cid": corredor_id,
                    "nombre": nombre,
                    "tipo": tipo,
                    "gjson": gjson,
                    "radio_m": z.get("radio_m"),
                    "perm": perm,
                },
            )
        elif z.get("lat") is not None and z.get("lng") is not None and z.get("radio_m"):
            radio = validar_ancho_m(float(z["radio_m"]))
            await db.execute(
                text("""
                    INSERT INTO tms_zona_ruta (corredor_id, nombre, tipo, geom, radio_m, permanencia_max_min)
                    VALUES (
                        :cid, :nombre, :tipo,
                        ST_MakeValid(
                            ST_Transform(
                                ST_Buffer(
                                    ST_Transform(ST_SetSRID(ST_MakePoint(:lng, :lat), 4326), 9377),
                                    :radio, 24
                                ),
                                4326
                            )
                        ),
                        :radio, :perm
                    )
                """),
                {
                    "cid": corredor_id,
                    "nombre": nombre,
                    "tipo": tipo,
                    "lat": float(z["lat"]),
                    "lng": float(z["lng"]),
                    "radio": radio,
                    "perm": perm,
                },
            )
        else:
            raise ErrorGeocerca(
                f"La zona '{nombre}' debe incluir 'geojson' o ('lat', 'lng', 'radio_m').", 422
            )


async def actualizar_corredor(
    db: AsyncSession,
    *,
    trazado_id: int,
    ancho_defecto_m: Optional[float] = None,
    tramos: Optional[List[Dict[str, Any]]] = None,
    zonas: Optional[List[Dict[str, Any]]] = None,
    notas: Optional[str] = None,
) -> Dict[str, Any]:
    """Modifica el corredor de un trazado en estado BORRADOR y recalcula polígonos."""
    fila = (await db.execute(
        text("""
            SELECT t.estado, c.id, c.ancho_defecto_m
            FROM tms_ruta_trazado t
            JOIN tms_geocerca_corredor c ON c.trazado_id = t.id
            WHERE t.id = :tid
        """),
        {"tid": trazado_id},
    )).first()
    if not fila:
        raise ErrorGeocerca("Trazado no encontrado.", 404)
    estado, corredor_id, ancho_actual = fila[0], int(fila[1]), float(fila[2])
    if estado != "BORRADOR":
        raise ErrorGeocerca(
            "Solo se pueden editar trazados en estado BORRADOR. Duplique la versión aprobada para crear un nuevo borrador.",
            409,
        )

    recalcular = False
    if ancho_defecto_m is not None:
        nuevo_ancho = validar_ancho_m(ancho_defecto_m)
        if nuevo_ancho != ancho_actual:
            await db.execute(
                text("UPDATE tms_geocerca_corredor SET ancho_defecto_m = :a WHERE id = :cid"),
                {"a": nuevo_ancho, "cid": corredor_id},
            )
            # Actualizar todos los tramos que conservaban el ancho por defecto anterior
            await db.execute(
                text("""
                    UPDATE tms_tramo_corredor
                    SET ancho_m = :a,
                        geom_poligono = ST_MakeValid(
                            ST_Transform(
                                ST_Buffer(ST_Transform(geom_linea, 9377), :a, 'endcap=round join=round'),
                                4326
                            )
                        )
                    WHERE corredor_id = :cid AND abs(ancho_m - :anterior) < 0.01
                """),
                {"a": nuevo_ancho, "anterior": ancho_actual, "cid": corredor_id},
            )
            recalcular = True

    if tramos:
        for tr in tramos:
            seq = int(tr["secuencia"])
            sets = []
            params: Dict[str, Any] = {"cid": corredor_id, "seq": seq}
            if tr.get("ancho_m") is not None:
                a_tr = validar_ancho_m(float(tr["ancho_m"]))
                sets.append("ancho_m = :a_tr")
                sets.append(
                    "geom_poligono = ST_MakeValid(ST_Transform("
                    "ST_Buffer(ST_Transform(geom_linea, 9377), :a_tr, 'endcap=round join=round'), 4326))"
                )
                params["a_tr"] = a_tr
                recalcular = True
            if "velocidad_max_kmh" in tr:
                sets.append("velocidad_max_kmh = :vel")
                params["vel"] = tr["velocidad_max_kmh"]
            if tr.get("tipo_zona"):
                tz = str(tr["tipo_zona"]).upper()
                if tz not in TIPOS_ZONA_TRAMO:
                    raise ErrorGeocerca(f"Tipo de zona de tramo inválido: {tz}", 422)
                sets.append("tipo_zona = :tz")
                params["tz"] = tz
            if sets:
                await db.execute(
                    text(f"UPDATE tms_tramo_corredor SET {', '.join(sets)} WHERE corredor_id = :cid AND secuencia = :seq"),
                    params,
                )

    if recalcular:
        await _recalcular_poligono_corredor(db, corredor_id)

    if zonas is not None:
        await _reemplazar_zonas(db, corredor_id, zonas)

    if notas is not None:
        await db.execute(
            text("UPDATE tms_ruta_trazado SET notas = :n, updated_at = now() WHERE id = :tid"),
            {"n": notas, "tid": trazado_id},
        )

    return await obtener_trazado_detalle(db, trazado_id)


async def aprobar_trazado(
    db: AsyncSession,
    *,
    trazado_id: int,
    usuario_id: int,
) -> Dict[str, Any]:
    """Aprueba un trazado, archiva el aprobado anterior y actualiza `tms_ruta`."""
    fila = (await db.execute(
        text("""
            SELECT t.ruta_id, t.estado, t.distancia_m, t.duracion_s,
                   ST_Y(ST_StartPoint(t.geom)), ST_X(ST_StartPoint(t.geom)),
                   ST_Y(ST_EndPoint(t.geom)),   ST_X(ST_EndPoint(t.geom)),
                   ST_IsValid(c.poligono_corredor)
            FROM tms_ruta_trazado t
            JOIN tms_geocerca_corredor c ON c.trazado_id = t.id
            WHERE t.id = :tid
        """),
        {"tid": trazado_id},
    )).first()
    if not fila:
        raise ErrorGeocerca("Trazado no encontrado.", 404)

    ruta_id, estado, dist_m, dur_s, olat, olng, dlat, dlng, valido = fila
    if estado == "ARCHIVADA":
        raise ErrorGeocerca("No se puede aprobar una versión archivada. Duplíquela primero.", 409)
    if not valido:
        raise ErrorGeocerca("El polígono del corredor no es topológicamente válido.", 422)

    await db.execute(
        text("""
            UPDATE tms_ruta_trazado
            SET estado = 'ARCHIVADA', updated_at = now()
            WHERE ruta_id = :rid AND estado = 'APROBADA' AND id <> :tid
        """),
        {"rid": ruta_id, "tid": trazado_id},
    )
    await db.execute(
        text("""
            UPDATE tms_ruta_trazado
            SET estado = 'APROBADA',
                aprobado_por_id = :uid,
                aprobado_en = now(),
                updated_at = now()
            WHERE id = :tid
        """),
        {"uid": usuario_id, "tid": trazado_id},
    )
    await db.execute(
        text("""
            UPDATE tms_ruta
            SET trazado_activo_id = :tid,
                distancia_km = round((:dist_m / 1000.0)::numeric, 2),
                tiempo_estimado_min = GREATEST(1, round((:dur_s / 60.0)::numeric))::integer,
                origen_lat = COALESCE(origen_lat, :olat),
                origen_lng = COALESCE(origen_lng, :olng),
                destino_lat = COALESCE(destino_lat, :dlat),
                destino_lng = COALESCE(destino_lng, :dlng)
            WHERE id = :rid
        """),
        {
            "tid": trazado_id,
            "dist_m": float(dist_m or 0),
            "dur_s": int(dur_s or 0),
            "olat": float(olat),
            "olng": float(olng),
            "dlat": float(dlat),
            "dlng": float(dlng),
            "rid": ruta_id,
        },
    )
    return await obtener_trazado_detalle(db, trazado_id)


async def duplicar_trazado(
    db: AsyncSession,
    *,
    trazado_id: int,
    usuario_id: Optional[int],
) -> Dict[str, Any]:
    """Clona cualquier trazado (incluyendo APROBADA) en un nuevo BORRADOR editable."""
    orig = (await db.execute(
        text("""
            SELECT t.ruta_id, t.distancia_m, t.duracion_s, t.perfil_vehiculo,
                   t.waypoints, t.fuente, t.notas, c.id AS corredor_id, c.ancho_defecto_m
            FROM tms_ruta_trazado t
            JOIN tms_geocerca_corredor c ON c.trazado_id = t.id
            WHERE t.id = :tid
        """),
        {"tid": trazado_id},
    )).first()
    if not orig:
        raise ErrorGeocerca("Trazado no encontrado.", 404)

    ruta_id = int(orig[0])
    ver = (await db.execute(
        text("SELECT COALESCE(MAX(version), 0) + 1 FROM tms_ruta_trazado WHERE ruta_id = :rid"),
        {"rid": ruta_id},
    )).scalar_one()

    nuevo_tid = (await db.execute(
        text("""
            INSERT INTO tms_ruta_trazado (
                ruta_id, version, estado, geom, distancia_m, duracion_s,
                perfil_vehiculo, waypoints, fuente, notas, creado_por_id
            )
            SELECT ruta_id, :ver, 'BORRADOR', geom, distancia_m, duracion_s,
                   perfil_vehiculo, waypoints, fuente, notas, :uid
            FROM tms_ruta_trazado
            WHERE id = :tid
            RETURNING id
        """),
        {"ver": ver, "uid": usuario_id, "tid": trazado_id},
    )).scalar_one()

    nuevo_cid = (await db.execute(
        text("""
            INSERT INTO tms_geocerca_corredor (
                trazado_id, ancho_defecto_m, poligono_corredor, poligono_simplificado, area_km2, version
            )
            SELECT :ntid, ancho_defecto_m, poligono_corredor, poligono_simplificado, area_km2, 1
            FROM tms_geocerca_corredor
            WHERE id = :cid
            RETURNING id
        """),
        {"ntid": nuevo_tid, "cid": int(orig[7])},
    )).scalar_one()

    await db.execute(
        text("""
            INSERT INTO tms_tramo_corredor (
                corredor_id, secuencia, km_inicio, km_fin, ancho_m,
                velocidad_max_kmh, tipo_zona, geom_linea, geom_poligono
            )
            SELECT :ncid, secuencia, km_inicio, km_fin, ancho_m,
                   velocidad_max_kmh, tipo_zona, geom_linea, geom_poligono
            FROM tms_tramo_corredor
            WHERE corredor_id = :cid
        """),
        {"ncid": nuevo_cid, "cid": int(orig[7])},
    )
    await db.execute(
        text("""
            INSERT INTO tms_zona_ruta (corredor_id, nombre, tipo, geom, radio_m, permanencia_max_min)
            SELECT :ncid, nombre, tipo, geom, radio_m, permanencia_max_min
            FROM tms_zona_ruta
            WHERE corredor_id = :cid
        """),
        {"ncid": nuevo_cid, "cid": int(orig[7])},
    )
    return await obtener_trazado_detalle(db, int(nuevo_tid))


async def listar_trazados_ruta(db: AsyncSession, ruta_id: int) -> List[Dict[str, Any]]:
    filas = (await db.execute(
        text("""
            SELECT t.id, t.ruta_id, t.version, t.estado, t.distancia_m, t.duracion_s,
                   t.fuente, t.notas, t.aprobado_en, t.created_at,
                   c.id AS corredor_id, c.ancho_defecto_m, c.area_km2,
                   (SELECT count(*) FROM tms_tramo_corredor tr WHERE tr.corredor_id = c.id) AS total_tramos,
                   (SELECT count(*) FROM tms_zona_ruta z WHERE z.corredor_id = c.id) AS total_zonas
            FROM tms_ruta_trazado t
            LEFT JOIN tms_geocerca_corredor c ON c.trazado_id = t.id
            WHERE t.ruta_id = :rid
            ORDER BY t.version DESC
        """),
        {"rid": ruta_id},
    )).all()
    return [
        {
            "id": int(f[0]),
            "ruta_id": int(f[1]),
            "version": int(f[2]),
            "estado": f[3],
            "distancia_m": float(f[4] or 0),
            "duracion_s": int(f[5] or 0),
            "fuente": f[6],
            "notas": f[7],
            "aprobado_en": f[8].isoformat() if f[8] else None,
            "created_at": f[9].isoformat() if f[9] else None,
            "corredor_id": int(f[10]) if f[10] else None,
            "ancho_defecto_m": float(f[11] or ANCHO_DEFECTO_M),
            "area_km2": float(f[12] or 0),
            "total_tramos": int(f[13] or 0),
            "total_zonas": int(f[14] or 0),
        }
        for f in filas
    ]


async def obtener_trazado_detalle(db: AsyncSession, trazado_id: int) -> Dict[str, Any]:
    f = (await db.execute(
        text("""
            SELECT t.id, t.ruta_id, t.version, t.estado,
                   ST_AsGeoJSON(t.geom, 6) AS linea_json,
                   t.distancia_m, t.duracion_s, t.perfil_vehiculo, t.waypoints,
                   t.fuente, t.notas, t.aprobado_por_id, t.aprobado_en, t.created_at,
                   c.id AS corredor_id, c.ancho_defecto_m, c.area_km2, c.version AS corredor_ver,
                   ST_AsGeoJSON(c.poligono_simplificado, 6) AS poly_simp_json,
                   (SELECT count(*) FROM tms_tramo_corredor tr WHERE tr.corredor_id = c.id) AS total_tramos
            FROM tms_ruta_trazado t
            LEFT JOIN tms_geocerca_corredor c ON c.trazado_id = t.id
            WHERE t.id = :tid
        """),
        {"tid": trazado_id},
    )).first()
    if not f:
        raise ErrorGeocerca("Trazado no encontrado.", 404)

    corredor_id = int(f[14]) if f[14] is not None else None
    zonas: List[Dict[str, Any]] = []
    if corredor_id is not None:
        z_rows = (await db.execute(
            text("""
                SELECT id, nombre, tipo, ST_AsGeoJSON(geom, 6), radio_m, permanencia_max_min
                FROM tms_zona_ruta
                WHERE corredor_id = :cid
                ORDER BY id
            """),
            {"cid": corredor_id},
        )).all()
        zonas = [
            {
                "id": int(z[0]),
                "nombre": z[1],
                "tipo": z[2],
                "geojson": json.loads(z[3]),
                "radio_m": float(z[4]) if z[4] is not None else None,
                "permanencia_max_min": int(z[5]) if z[5] is not None else None,
            }
            for z in z_rows
        ]

    return {
        "id": int(f[0]),
        "ruta_id": int(f[1]),
        "version": int(f[2]),
        "estado": f[3],
        "geojson_linea": json.loads(f[4]),
        "distancia_m": float(f[5] or 0),
        "duracion_s": int(f[6] or 0),
        "perfil_vehiculo": f[7] or {},
        "waypoints": f[8] or [],
        "fuente": f[9],
        "notas": f[10],
        "aprobado_por_id": int(f[11]) if f[11] is not None else None,
        "aprobado_en": f[12].isoformat() if f[12] else None,
        "created_at": f[13].isoformat() if f[13] else None,
        "corredor": {
            "id": corredor_id,
            "ancho_defecto_m": float(f[15] or ANCHO_DEFECTO_M),
            "area_km2": float(f[16] or 0),
            "version": int(f[17] or 1),
            "geojson_corredor": json.loads(f[18]) if f[18] else None,
            "total_tramos": int(f[19] or 0),
            "zonas": zonas,
        } if corredor_id is not None else None,
    }


async def listar_tramos_bbox(
    db: AsyncSession,
    *,
    trazado_id: int,
    bbox: Optional[Tuple[float, float, float, float]] = None,
    limit: int = 120,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """Lista tramos de un corredor, filtrados por viewport `bbox=(min_lng, min_lat, max_lng, max_lat)`."""
    params: Dict[str, Any] = {
        "tid": trazado_id,
        "lim": max(1, min(400, int(limit))),
        "off": max(0, int(offset)),
    }
    filtro_bbox = ""
    if bbox is not None:
        min_lng, min_lat, max_lng, max_lat = bbox
        filtro_bbox = (
            " AND tr.geom_poligono && ST_MakeEnvelope(:min_lng, :min_lat, :max_lng, :max_lat, 4326)"
        )
        params.update(min_lng=min_lng, min_lat=min_lat, max_lng=max_lng, max_lat=max_lat)

    rows = (await db.execute(
        text(f"""
            SELECT tr.id, tr.secuencia, tr.km_inicio, tr.km_fin, tr.ancho_m,
                   tr.velocidad_max_kmh, tr.tipo_zona,
                   ST_AsGeoJSON(tr.geom_linea, 6),
                   ST_AsGeoJSON(tr.geom_poligono, 6)
            FROM tms_tramo_corredor tr
            JOIN tms_geocerca_corredor c ON c.id = tr.corredor_id
            WHERE c.trazado_id = :tid {filtro_bbox}
            ORDER BY tr.secuencia
            LIMIT :lim OFFSET :off
        """),
        params,
    )).all()
    return [
        {
            "id": int(r[0]),
            "secuencia": int(r[1]),
            "km_inicio": float(r[2]),
            "km_fin": float(r[3]),
            "ancho_m": float(r[4]),
            "velocidad_max_kmh": float(r[5]) if r[5] is not None else None,
            "tipo_zona": r[6],
            "geojson_linea": json.loads(r[7]),
            "geojson_poligono": json.loads(r[8]),
        }
        for r in rows
    ]


async def exportar_trazado_geojson(db: AsyncSession, trazado_id: int) -> Dict[str, Any]:
    det = await obtener_trazado_detalle(db, trazado_id)
    features = [
        {
            "type": "Feature",
            "properties": {
                "capa": "trazado",
                "trazado_id": det["id"],
                "ruta_id": det["ruta_id"],
                "version": det["version"],
                "estado": det["estado"],
                "distancia_m": det["distancia_m"],
                "duracion_s": det["duracion_s"],
            },
            "geometry": det["geojson_linea"],
        }
    ]
    corredor = det.get("corredor")
    if corredor and corredor.get("geojson_corredor"):
        features.append({
            "type": "Feature",
            "properties": {
                "capa": "corredor",
                "ancho_defecto_m": corredor["ancho_defecto_m"],
                "area_km2": corredor["area_km2"],
            },
            "geometry": corredor["geojson_corredor"],
        })
        for z in corredor.get("zonas") or []:
            features.append({
                "type": "Feature",
                "properties": {
                    "capa": "zona",
                    "nombre": z["nombre"],
                    "tipo": z["tipo"],
                    "radio_m": z.get("radio_m"),
                },
                "geometry": z["geojson"],
            })
    return {"type": "FeatureCollection", "features": features}


async def exportar_trazado_kml(db: AsyncSession, trazado_id: int) -> str:
    """Genera un documento KML estándar con el trazado, el corredor y las zonas."""
    f = (await db.execute(
        text("""
            SELECT t.id, t.version, t.estado, r.nombre,
                   ST_AsKML(t.geom, 6) AS kml_linea,
                   ST_AsKML(c.poligono_simplificado, 6) AS kml_poly,
                   c.id AS corredor_id
            FROM tms_ruta_trazado t
            JOIN tms_ruta r ON r.id = t.ruta_id
            LEFT JOIN tms_geocerca_corredor c ON c.trazado_id = t.id
            WHERE t.id = :tid
        """),
        {"tid": trazado_id},
    )).first()
    if not f:
        raise ErrorGeocerca("Trazado no encontrado.", 404)

    nombre = xml_escape(f"{f[3]} (v{f[1]} - {f[2]})")
    placemarks = [
        f"<Placemark><name>Trazado {nombre}</name>{f[4]}</Placemark>",
    ]
    if f[5]:
        placemarks.append(
            f"<Placemark><name>Corredor {nombre}</name>{f[5]}</Placemark>"
        )
    if f[6]:
        z_rows = (await db.execute(
            text("SELECT nombre, tipo, ST_AsKML(geom, 6) FROM tms_zona_ruta WHERE corredor_id = :cid"),
            {"cid": int(f[6])},
        )).all()
        for zn, zt, zkml in z_rows:
            placemarks.append(
                f"<Placemark><name>{xml_escape(f'{zn} ({zt})')}</name>{zkml}</Placemark>"
            )

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<kml xmlns="http://www.opengis.net/kml/2.2">\n'
        f"  <Document><name>{nombre}</name>\n"
        + "\n".join(f"    {pm}" for pm in placemarks)
        + "\n  </Document>\n</kml>\n"
    )
