"""TMS Profundidad (Fase 3): Modelo analítico SQL agrupado para el Tablero Interactivo."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import get_current_user

router = APIRouter()


async def _tabla_existe(db: AsyncSession, tabla: str) -> bool:
    return bool((await db.execute(text("SELECT to_regclass(:t) IS NOT NULL"), {"t": tabla})).scalar())


async def _columna_existe(db: AsyncSession, tabla: str, columna: str) -> bool:
    return bool(
        (
            await db.execute(
                text(
                    """
                    SELECT EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_schema = ANY(current_schemas(false))
                          AND table_name = :t AND column_name = :c
                    )
                    """
                ),
                {"t": tabla, "c": columna},
            )
        ).scalar()
    )


def _rango_fechas(periodo: str, desde: Optional[str], hasta: Optional[str]) -> Tuple[Optional[datetime], datetime, Optional[datetime], Optional[datetime]]:
    now = datetime.now(timezone.utc)
    if desde and hasta:
        try:
            d0 = datetime.fromisoformat(desde.replace("Z", "+00:00"))
            d1 = datetime.fromisoformat(hasta.replace("Z", "+00:00"))
            if d0.tzinfo is None:
                d0 = d0.replace(tzinfo=timezone.utc)
            if d1.tzinfo is None:
                d1 = d1.replace(tzinfo=timezone.utc)
            span = max(d1 - d0, timedelta(days=1))
            return d0, d1, d0 - span, d0
        except ValueError:
            pass

    dias_map = {"7d": 7, "30d": 30, "90d": 90, "12m": 365}
    if periodo in dias_map:
        d = dias_map[periodo]
        d0 = now - timedelta(days=d)
        return d0, now, d0 - timedelta(days=d), d0
    return None, now, None, None


@router.get("/dashboard/modelo")
async def obtener_modelo_dashboard_tms(
    periodo: str = Query("30d", description="7d|30d|90d|12m|todo"),
    desde: Optional[str] = Query(None),
    hasta: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> Dict[str, Any]:
    d0, d1, p0, p1 = _rango_fechas(periodo, desde, hasta)

    tiene_veh = await _tabla_existe(db, "tms_vehiculo")
    tiene_ruta = await _tabla_existe(db, "tms_ruta")
    tiene_gen = await _tabla_existe(db, "generadores_carga")
    tiene_hcm_cond = await _tabla_existe(db, "hcm_conductor")
    tiene_hcm_col = await _tabla_existe(db, "hcm_colaborador")
    tiene_costo = await _tabla_existe(db, "tms_costo_viaje")
    tiene_alerta = await _tabla_existe(db, "tms_alerta")
    tiene_zona = await _tabla_existe(db, "tms_zona")

    veh_join = "LEFT JOIN tms_vehiculo veh ON veh.id = v.vehiculo_id" if tiene_veh else ""
    veh_expr = "COALESCE(veh.placa, 'Sin vehículo')" if tiene_veh else "'Sin vehículo'"
    ruta_join = "LEFT JOIN tms_ruta r ON r.id = v.ruta_id" if tiene_ruta else ""
    ruta_expr = "COALESCE(r.nombre, 'Sin ruta')" if tiene_ruta else "'Sin ruta'"
    gen_join = "LEFT JOIN generadores_carga g ON g.id = v.generador_id" if tiene_gen else ""
    gen_expr = "COALESCE(g.razon_social, 'Sin cliente')" if tiene_gen else "'Sin cliente'"
    if tiene_hcm_cond and tiene_hcm_col:
        cond_join = "LEFT JOIN hcm_conductor hc ON hc.id = v.conductor_hcm_id LEFT JOIN hcm_colaborador col ON col.id = hc.colaborador_id"
        cond_expr = "COALESCE(NULLIF(TRIM(COALESCE(col.nombres,'') || ' ' || COALESCE(col.apellidos,'')), ''), 'Sin conductor')"
    else:
        cond_join = ""
        cond_expr = "'Sin conductor'"

    costo_join = "LEFT JOIN tms_costo_viaje c ON c.viaje_id = v.id" if tiene_costo else ""
    costo_expr = "COALESCE(c.total_costos, 0)" if tiene_costo else "0"

    if tiene_alerta:
        desv_join = """
            LEFT JOIN (
                SELECT viaje_id, COUNT(*) AS desvios
                FROM tms_alerta
                WHERE tipo::text = 'DESVIO_RUTA' AND viaje_id IS NOT NULL
                GROUP BY viaje_id
            ) dv ON dv.viaje_id = v.id
        """
        desv_expr = "COALESCE(dv.desvios, 0)"
    else:
        desv_join = ""
        desv_expr = "0"

    # Mapa ciudad -> zona si existen zonas configuradas
    ciudad_a_zona: Dict[str, str] = {}
    if tiene_zona:
        zrows = (await db.execute(text("SELECT nombre, ciudades FROM tms_zona WHERE COALESCE(activo, true) = true"))).mappings().all()
        for zr in zrows:
            raw_c = zr.get("ciudades") or ""
            for token in raw_c.replace("|", ",").replace("[", "").replace("]", "").replace('"', "").split(","):
                t = token.strip().lower()
                if t:
                    ciudad_a_zona[t] = zr["nombre"]

    def _zona_de(ciudad: Optional[str]) -> str:
        if not ciudad:
            return "Sin zona"
        return ciudad_a_zona.get(ciudad.strip().lower(), "Otras zonas")

    where_fecha = "AND v.created_at >= :d0 AND v.created_at <= :d1" if d0 else ""
    params: Dict[str, Any] = {"d0": d0, "d1": d1} if d0 else {}

    # 1. Tabla de hechos de viajes agrupada por dimensiones
    sql_viajes = f"""
        SELECT
            TO_CHAR(v.created_at AT TIME ZONE 'America/Bogota', 'YYYY-MM-DD') AS dia,
            TO_CHAR(v.created_at AT TIME ZONE 'America/Bogota', 'IYYY-"W"IW') AS semana,
            TO_CHAR(v.created_at AT TIME ZONE 'America/Bogota', 'YYYY-MM') AS mes,
            v.estado::text AS estado,
            {gen_expr} AS cliente,
            {ruta_expr} AS ruta,
            COALESCE(NULLIF(TRIM(v.origen_ciudad), ''), 'Sin origen') AS origen,
            COALESCE(NULLIF(TRIM(v.destino_ciudad), ''), 'Sin destino') AS destino,
            COALESCE(v.tipo_servicio::text, 'NACIONAL') AS tipo_servicio,
            {veh_expr} AS vehiculo,
            {cond_expr} AS conductor,
            COUNT(*) AS viajes,
            COUNT(*) FILTER (WHERE v.otif_on_time IS NOT NULL) AS otif_eval,
            COUNT(*) FILTER (WHERE v.otif_on_time = true AND COALESCE(v.otif_in_full, true) = true) AS otif_ok,
            COUNT(*) FILTER (
                WHERE v.fecha_programada_entrega IS NOT NULL
                  AND COALESCE(v.fecha_real_entrega, NOW()) > v.fecha_programada_entrega
                  AND v.estado::text NOT IN ('CANCELADO')
            ) AS retrasados,
            COALESCE(SUM(
                CASE
                    WHEN v.fecha_programada_entrega IS NOT NULL
                         AND COALESCE(v.fecha_real_entrega, NOW()) > v.fecha_programada_entrega
                         AND v.estado::text NOT IN ('CANCELADO')
                    THEN GREATEST(0, EXTRACT(EPOCH FROM (COALESCE(v.fecha_real_entrega, NOW()) - v.fecha_programada_entrega)) / 60.0)
                    ELSE 0
                END
            ), 0) AS minutos_retraso,
            COALESCE(SUM(CASE WHEN COALESCE(v.peso_kg, 1) > 0 THEN COALESCE(v.distancia_km, 0) ELSE 0 END), 0) AS km_carga,
            COALESCE(SUM(CASE WHEN COALESCE(v.peso_kg, 1) <= 0 THEN COALESCE(v.distancia_km, 0) ELSE 0 END), 0) AS km_vacios,
            COALESCE(SUM({costo_expr}), 0) AS costo_total,
            COALESCE(SUM(COALESCE(v.valor_flete, 0)), 0) AS ingreso_flete,
            COALESCE(SUM({desv_expr}), 0) AS desvios
        FROM tms_viaje v
        {veh_join}
        {ruta_join}
        {gen_join}
        {cond_join}
        {costo_join}
        {desv_join}
        WHERE v.deleted_at IS NULL {where_fecha}
        GROUP BY 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11
    """
    v_rows = (await db.execute(text(sql_viajes), params)).mappings().all()
    viajes_cols = [
        "dia", "semana", "mes", "estado", "cliente", "ruta", "origen", "destino",
        "tipo_servicio", "vehiculo", "conductor", "zona",
        "viajes", "otif_eval", "otif_ok", "retrasados", "minutos_retraso",
        "km_carga", "km_vacios", "costo_total", "ingreso_flete", "desvios",
    ]
    viajes_filas = [
        [
            r["dia"], r["semana"], r["mes"], r["estado"], r["cliente"], r["ruta"],
            r["origen"], r["destino"], r["tipo_servicio"], r["vehiculo"], r["conductor"],
            _zona_de(r["destino"]),
            int(r["viajes"] or 0), int(r["otif_eval"] or 0), int(r["otif_ok"] or 0),
            int(r["retrasados"] or 0), round(float(r["minutos_retraso"] or 0), 1),
            round(float(r["km_carga"] or 0), 1), round(float(r["km_vacios"] or 0), 1),
            round(float(r["costo_total"] or 0), 2), round(float(r["ingreso_flete"] or 0), 2),
            int(r["desvios"] or 0),
        ]
        for r in v_rows
    ]

    # 2. Causas de incumplimiento OTIF
    sql_causas = f"""
        SELECT
            TO_CHAR(v.created_at AT TIME ZONE 'America/Bogota', 'YYYY-MM') AS mes,
            v.estado::text AS estado,
            {gen_expr} AS cliente,
            {ruta_expr} AS ruta,
            COALESCE(NULLIF(TRIM(v.destino_ciudad), ''), 'Sin destino') AS destino,
            COALESCE(NULLIF(TRIM(v.otif_motivo), ''), 'Sin motivo especificado') AS causa,
            COUNT(*) AS casos
        FROM tms_viaje v
        {ruta_join}
        {gen_join}
        WHERE v.deleted_at IS NULL {where_fecha}
          AND (v.otif_on_time = false OR v.otif_in_full = false)
        GROUP BY 1, 2, 3, 4, 5, 6
    """
    c_rows = (await db.execute(text(sql_causas), params)).mappings().all()
    otif_causas_cols = ["mes", "estado", "cliente", "ruta", "zona", "causa", "casos"]
    otif_causas_filas = [
        [r["mes"], r["estado"], r["cliente"], r["ruta"], _zona_de(r["destino"]), r["causa"], int(r["casos"] or 0)]
        for r in c_rows
    ]

    # 3. Alertas por tipo y estado, con tiempos medios de reconocimiento y cierre
    alertas_cols = [
        "mes", "tipo_alerta", "estado_alerta", "nivel", "vehiculo", "conductor",
        "ruta", "cliente", "zona",
        "alertas", "min_reconocer_sum", "reconocidas_cnt", "min_cerrar_sum", "cerradas_cnt",
    ]
    alertas_filas: List[List[Any]] = []
    if tiene_alerta:
        tiene_rec = await _columna_existe(db, "tms_alerta", "reconocida_en")
        tiene_cer = await _columna_existe(db, "tms_alerta", "cerrada_en")
        tiene_est = await _columna_existe(db, "tms_alerta", "estado")
        est_expr = "COALESCE(a.estado, 'NUEVA')" if tiene_est else "'NUEVA'"
        rec_sum = "COALESCE(SUM(GREATEST(0, EXTRACT(EPOCH FROM (a.reconocida_en - a.fecha_alerta)) / 60.0)) FILTER (WHERE a.reconocida_en IS NOT NULL), 0)" if tiene_rec else "0"
        rec_cnt = "COUNT(*) FILTER (WHERE a.reconocida_en IS NOT NULL)" if tiene_rec else "0"
        cer_sum = "COALESCE(SUM(GREATEST(0, EXTRACT(EPOCH FROM (a.cerrada_en - a.fecha_alerta)) / 60.0)) FILTER (WHERE a.cerrada_en IS NOT NULL), 0)" if tiene_cer else "0"
        cer_cnt = "COUNT(*) FILTER (WHERE a.cerrada_en IS NOT NULL)" if tiene_cer else "0"
        where_al = "AND a.fecha_alerta >= :d0 AND a.fecha_alerta <= :d1" if d0 else ""

        sql_al = f"""
            SELECT
                TO_CHAR(a.fecha_alerta AT TIME ZONE 'America/Bogota', 'YYYY-MM') AS mes,
                a.tipo::text AS tipo_alerta,
                {est_expr} AS estado_alerta,
                a.nivel::text AS nivel,
                {veh_expr} AS vehiculo,
                {cond_expr} AS conductor,
                {ruta_expr} AS ruta,
                {gen_expr} AS cliente,
                COALESCE(NULLIF(TRIM(v.destino_ciudad), ''), 'Sin destino') AS destino,
                COUNT(*) AS alertas,
                {rec_sum} AS min_reconocer_sum,
                {rec_cnt} AS reconocidas_cnt,
                {cer_sum} AS min_cerrar_sum,
                {cer_cnt} AS cerradas_cnt
            FROM tms_alerta a
            LEFT JOIN tms_viaje v ON v.id = a.viaje_id
            {veh_join}
            {ruta_join}
            {gen_join}
            {cond_join}
            WHERE 1=1 {where_al}
            GROUP BY 1, 2, 3, 4, 5, 6, 7, 8, 9
        """
        a_rows = (await db.execute(text(sql_al), params)).mappings().all()
        alertas_filas = [
            [
                r["mes"], r["tipo_alerta"], r["estado_alerta"], r["nivel"],
                r["vehiculo"], r["conductor"], r["ruta"], r["cliente"], _zona_de(r["destino"]),
                int(r["alertas"] or 0),
                round(float(r["min_reconocer_sum"] or 0), 1), int(r["reconocidas_cnt"] or 0),
                round(float(r["min_cerrar_sum"] or 0), 1), int(r["cerradas_cnt"] or 0),
            ]
            for r in a_rows
        ]

    # 4. Utilización de flota
    vehiculos_totales = 0
    if tiene_veh:
        vehiculos_totales = int((await db.execute(text("SELECT COUNT(*) FROM tms_vehiculo WHERE deleted_at IS NULL"))).scalar() or 0)
    vehiculos_usados = int(
        (
            await db.execute(
                text(f"SELECT COUNT(DISTINCT vehiculo_id) FROM tms_viaje v WHERE v.deleted_at IS NULL AND v.vehiculo_id IS NOT NULL {where_fecha}"),
                params,
            )
        ).scalar()
        or 0
    )
    utilizacion_pct = round(100.0 * vehiculos_usados / vehiculos_totales, 1) if vehiculos_totales > 0 else 0.0

    # 5. Resumen del periodo anterior para comparación
    periodo_anterior: Dict[str, Any] = {
        "viajes": 0, "otif_pct": None, "retrasados": 0, "minutos_retraso": 0.0,
        "costo_por_km": None, "km_totales": 0.0, "alertas": 0, "desvios": 0,
    }
    if p0 and p1:
        p_params = {"p0": p0, "p1": p1}
        prev_v = (
            await db.execute(
                text(
                    f"""
                    SELECT
                        COUNT(*) AS viajes,
                        COUNT(*) FILTER (WHERE v.otif_on_time IS NOT NULL) AS otif_eval,
                        COUNT(*) FILTER (WHERE v.otif_on_time = true AND COALESCE(v.otif_in_full, true) = true) AS otif_ok,
                        COUNT(*) FILTER (
                            WHERE v.fecha_programada_entrega IS NOT NULL
                              AND COALESCE(v.fecha_real_entrega, NOW()) > v.fecha_programada_entrega
                              AND v.estado::text NOT IN ('CANCELADO')
                        ) AS retrasados,
                        COALESCE(SUM(
                            CASE WHEN v.fecha_programada_entrega IS NOT NULL
                                      AND COALESCE(v.fecha_real_entrega, NOW()) > v.fecha_programada_entrega
                                      AND v.estado::text NOT IN ('CANCELADO')
                                 THEN GREATEST(0, EXTRACT(EPOCH FROM (COALESCE(v.fecha_real_entrega, NOW()) - v.fecha_programada_entrega)) / 60.0)
                                 ELSE 0 END
                        ), 0) AS minutos_retraso,
                        COALESCE(SUM(COALESCE(v.distancia_km, 0)), 0) AS km_totales,
                        COALESCE(SUM({costo_expr}), 0) AS costo_total
                    FROM tms_viaje v
                    {costo_join}
                    WHERE v.deleted_at IS NULL AND v.created_at >= :p0 AND v.created_at < :p1
                    """
                ),
                p_params,
            )
        ).mappings().first()
        if prev_v:
            oe = int(prev_v["otif_eval"] or 0)
            oo = int(prev_v["otif_ok"] or 0)
            km = float(prev_v["km_totales"] or 0)
            ct = float(prev_v["costo_total"] or 0)
            periodo_anterior["viajes"] = int(prev_v["viajes"] or 0)
            periodo_anterior["otif_pct"] = round(100.0 * oo / oe, 1) if oe > 0 else None
            periodo_anterior["retrasados"] = int(prev_v["retrasados"] or 0)
            periodo_anterior["minutos_retraso"] = round(float(prev_v["minutos_retraso"] or 0), 1)
            periodo_anterior["km_totales"] = round(km, 1)
            periodo_anterior["costo_por_km"] = round(ct / km, 2) if km > 0 else None
        if tiene_alerta:
            prev_al = (
                await db.execute(
                    text(
                        """
                        SELECT COUNT(*) AS alertas,
                               COUNT(*) FILTER (WHERE tipo::text = 'DESVIO_RUTA') AS desvios
                        FROM tms_alerta
                        WHERE fecha_alerta >= :p0 AND fecha_alerta < :p1
                        """
                    ),
                    p_params,
                )
            ).mappings().first()
            if prev_al:
                periodo_anterior["alertas"] = int(prev_al["alertas"] or 0)
                periodo_anterior["desvios"] = int(prev_al["desvios"] or 0)

    # 6. Lista de viajes del periodo (top 200 más recientes) para drill-down directo a Vista 360
    sql_lista = f"""
        SELECT
            v.id, v.codigo, v.estado::text AS estado,
            TO_CHAR(v.created_at AT TIME ZONE 'America/Bogota', 'YYYY-MM-DD') AS dia,
            TO_CHAR(v.created_at AT TIME ZONE 'America/Bogota', 'IYYY-"W"IW') AS semana,
            TO_CHAR(v.created_at AT TIME ZONE 'America/Bogota', 'YYYY-MM') AS mes,
            COALESCE(NULLIF(TRIM(v.origen_ciudad), ''), 'Sin origen') AS origen,
            COALESCE(NULLIF(TRIM(v.destino_ciudad), ''), 'Sin destino') AS destino,
            COALESCE(v.tipo_servicio::text, 'NACIONAL') AS tipo_servicio,
            v.vehiculo_id, {veh_expr} AS vehiculo,
            v.conductor_hcm_id AS conductor_id, {cond_expr} AS conductor,
            v.ruta_id, {ruta_expr} AS ruta,
            v.generador_id AS cliente_id, {gen_expr} AS cliente,
            v.otif_on_time, v.otif_in_full, v.otif_motivo,
            COALESCE(v.distancia_km, 0) AS distancia_km,
            {costo_expr} AS costo_total,
            {desv_expr} AS desvios,
            CASE
                WHEN v.fecha_programada_entrega IS NOT NULL
                     AND COALESCE(v.fecha_real_entrega, NOW()) > v.fecha_programada_entrega
                     AND v.estado::text NOT IN ('CANCELADO')
                THEN ROUND(GREATEST(0, EXTRACT(EPOCH FROM (COALESCE(v.fecha_real_entrega, NOW()) - v.fecha_programada_entrega)) / 60.0)::numeric, 1)
                ELSE 0
            END AS retraso_min
        FROM tms_viaje v
        {veh_join}
        {ruta_join}
        {gen_join}
        {cond_join}
        {costo_join}
        {desv_join}
        WHERE v.deleted_at IS NULL {where_fecha}
        ORDER BY v.created_at DESC
        LIMIT 200
    """
    l_rows = (await db.execute(text(sql_lista), params)).mappings().all()
    viajes_lista = [
        {
            "id": r["id"],
            "codigo": r["codigo"],
            "estado": r["estado"],
            "dia": r["dia"],
            "semana": r["semana"],
            "mes": r["mes"],
            "origen": r["origen"],
            "destino": r["destino"],
            "zona": _zona_de(r["destino"]),
            "tipo_servicio": r["tipo_servicio"],
            "vehiculo_id": r["vehiculo_id"],
            "vehiculo": r["vehiculo"],
            "conductor_id": r["conductor_id"],
            "conductor": r["conductor"],
            "ruta_id": r["ruta_id"],
            "ruta": r["ruta"],
            "cliente_id": r["cliente_id"],
            "cliente": r["cliente"],
            "otif_ok": (r["otif_on_time"] is True and r["otif_in_full"] is not False) if r["otif_on_time"] is not None else None,
            "otif_motivo": r["otif_motivo"],
            "distancia_km": float(r["distancia_km"] or 0),
            "costo_total": float(r["costo_total"] or 0),
            "desvios": int(r["desvios"] or 0),
            "retraso_min": float(r["retraso_min"] or 0),
        }
        for r in l_rows
    ]

    return {
        "periodo": periodo,
        "desde": d0.isoformat() if d0 else None,
        "hasta": d1.isoformat(),
        "flota": {
            "vehiculos_totales": vehiculos_totales,
            "vehiculos_usados": vehiculos_usados,
            "utilizacion_pct": utilizacion_pct,
        },
        "periodo_anterior": periodo_anterior,
        "viajes": {"columnas": viajes_cols, "filas": viajes_filas},
        "otif_causas": {"columnas": otif_causas_cols, "filas": otif_causas_filas},
        "alertas": {"columnas": alertas_cols, "filas": alertas_filas},
        "viajes_lista": viajes_lista,
    }
