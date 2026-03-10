#!/usr/bin/env python3
"""
Manufacture Resources - Sistema de reportes de manufactura
Generación de reportes de manufactura (OF, Calidad y Reparaciones) con análisis por usuario
"""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from odoo_connect import setup_odoo_connection
from user_filter import apply_user_exclusion_filter
import xmlrpc.client
import json

# =========================
# Config
# =========================
TZ_NAME = "America/Mexico_City"
TZ = ZoneInfo(TZ_NAME)

# =========================
# Main
# =========================
def execute_manufacture_report(params):
    """
    Ejecutor principal del reporte de manufactura
    """
    try:
        # PASO 1: Cargar credenciales y conectar a Odoo
        odoo_connection = setup_odoo_connection()

        # PASO 2: Generar reporte de manufactura
        result = manufacture_report_internal(odoo_connection)

        # PASO 3: Generar filtrado por usuario
        return apply_user_exclusion_filter(result, params)

    except Exception as e:
        raise Exception(f"Error en reporte de manufactura: {str(e)}")

# =========================
# Time helpers
# =========================
def parse_utc(dt_str):
    """Parsea datetime de Odoo (UTC): 'YYYY-MM-DD HH:MM:SS'"""
    if not dt_str:
        return None
    return datetime.strptime(dt_str, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)


def days_since(dt_str, now=None):
    """Calcula días transcurridos desde dt_str hasta now"""
    if not dt_str:
        return 0.0
    now = now or datetime.now(TZ)
    dt = parse_utc(dt_str).astimezone(TZ)
    return max(0.0, (now - dt).total_seconds() / 86400.0)


def fmt_days(d):
    """Formatea días con 1 decimal"""
    return f"{(d or 0.0):.1f}"


# =========================
# Formatting helpers
# =========================
def get_user_label(rec):
    """Extrae nombre de usuario del registro"""
    u = rec.get("user_id")
    return u[1] if isinstance(u, (list, tuple)) and len(u) == 2 else "Sin asignar"


def top_n_oldest(records, n=5, date_field="write_date"):
    """Retorna los top N registros más antiguos como lista de tuplas (days, rec)"""
    enriched = []
    for r in records:
        d = days_since(r.get(date_field))
        enriched.append((d, r))
    enriched.sort(key=lambda x: x[0], reverse=True)
    return enriched[:n]


# =========================
# Helpers de formato
# =========================
def fmt_date_field(rec, field="write_date"):
    """Formatea un campo datetime de Odoo a 'DD/MM/YYYY'.
    Si no puede parsear, devuelve los primeros 10 chars (YYYY-MM-DD)"""
    val = rec.get(field) if isinstance(rec, dict) else None
    if not val:
        return ""
    try:
        dt = parse_utc(val).astimezone(TZ)
        return dt.strftime("%d/%m/%Y")
    except Exception:
        return (val or "")[:10]


def truncate_text(s, limit=50):
    if not s:
        return ""
    s = str(s)
    return s if len(s) <= limit else s[:limit] + "..."




# Las funciones setup_odoo_connection() y load_environment_variables()
# ahora están centralizadas en odoo_connect.py


def manufacture_report_internal(odoo_connection,params=None):
    """
    Ejecuta el reporte de manufactura con datos de OF, Calidad y Reparaciones.
    """
    # Fecha de corte (hoy o personalizada)
    today = datetime.now(TZ)
    if isinstance(params, dict) and params.get("fecha_corte"):
        y, m, d = map(int, params["fecha_corte"].split("-"))
        today = datetime(y, m, d, tzinfo=TZ)

    db = odoo_connection["db"]
    uid = odoo_connection["uid"]
    password = odoo_connection["password"]
    models = odoo_connection["models"]

    # Helper para search_read
    def sr(model, domain, fields, limit=0, order=None):
        args = [domain]
        kwargs = {"fields": fields}
        if limit:
            kwargs["limit"] = limit
        if order:
            kwargs["order"] = order
        return models.execute_kw(db, uid, password, model, "search_read", args, kwargs)

    # ===== PRODUCCIÓN (mrp.production) =====
    of_fields = [
        "id",
        "name",
        "state",
        "user_id",
        "product_id",
        "product_qty",
        "date_start",
        "date_finished",
        "write_date",
    ]
    of_open = sr(
        "mrp.production",
        [("state", "not in", ["done", "cancel"])],
        of_fields,
        order="write_date asc",
    )

    # ===== CALIDAD (quality.alert) =====
    qa_fields = ["id", "name", "user_id", "create_date", "write_date", "stage_id"]
    qa_open = sr(
        "quality.alert",
        [("stage_id", "!=", 4)],  # IDs de etapas que no sean resuelto
        qa_fields,
        order="write_date asc",
    )

    # ===== REPARACIONES (mrp.repair) =====
    # Intentar obtener reparaciones si el modelo existe
    try:
        rep_fields = [
            "id",
            "name",
            "user_id",
            "state",
            "create_date",
            "write_date",
            "priority",
        ]
        rep_open = sr(
            "repair.order",
            [
                ("state", "not in", ["done", "cancel"]),
                "|",
                ("sale_order_id", "=", False),
                ("sale_order_id.state", "not in", ["draft", "sent"]),
            ],
            rep_fields,
            order="write_date asc",
        )
    except Exception as e:
        # Si el modelo no existe, usar lista vacía
        rep_open = []

    # ===== Agregación por responsable =====
    users = set()
    for rec in of_open + qa_open + rep_open:
        users.add(get_user_label(rec))
    if not users:
        users = {"Sin asignar"}

    per_user = {u: {"OF": [], "QA": [], "REP": []} for u in users}
    for r in of_open:
        per_user[get_user_label(r)]["OF"].append(r)
    for r in qa_open:
        per_user[get_user_label(r)]["QA"].append(r)
    for r in rep_open:
        per_user[get_user_label(r)]["REP"].append(r)

    # ===== CÁLCULO DE KPIs GLOBALES =====
    from datetime import timedelta

    # Constantes
    UMBRAL_DIAS_WIP = 7
    SLA_ALERT_DAYS = 5
    SLA_REPAIR_HOURS = 72
    SLA_REPAIR_DAYS = SLA_REPAIR_HOURS / 24.0

    # --- 1. Datos de OF (últimos 30 días) ---
    fecha_inicio = today - timedelta(days=30)
    fecha_inicio_str = fecha_inicio.strftime("%Y-%m-%d 00:00:00")

    # OF creadas (últimos 30 días)
    of_creadas_30d = sr(
        "mrp.production",
        [("create_date", ">=", fecha_inicio_str)],
        ["id", "create_date"],
    )
    total_of_creadas = len(of_creadas_30d)

    # OF completadas (últimos 30 días)
    of_cerradas = sr(
        "mrp.production",
        [("state", "=", "done"), ("date_finished", ">=", fecha_inicio_str)],
        ["id", "date_start", "date_finished"],
    )
    total_of_completadas = len(of_cerradas)

    # % OF cerradas a tiempo (lead time <= UMBRAL_DIAS_WIP)
    of_closed_on_time = 0
    lead_times = []
    for rec in of_cerradas:
        if rec.get("date_start") and rec.get("date_finished"):
            start = parse_utc(rec["date_start"])
            finished = parse_utc(rec["date_finished"])
            if start and finished:
                days_diff = (finished - start).total_seconds() / 86400.0
                lead_times.append(days_diff)
                if days_diff <= UMBRAL_DIAS_WIP:
                    of_closed_on_time += 1

    pct_of_closed_on_time = (
        (of_closed_on_time / total_of_completadas * 100)
        if total_of_completadas > 0
        else 0.0
    )
    avg_lead_time = (sum(lead_times) / len(lead_times)) if lead_times else 0.0

    # % WIP on-track (días sin avance <= UMBRAL_DIAS_WIP)
    wip_on_track = sum(
        1
        for x in of_open
        if days_since(x.get("write_date"), now=today) <= UMBRAL_DIAS_WIP
    )
    pct_wip_on_track = (wip_on_track / len(of_open) * 100) if len(of_open) > 0 else 0.0

    # Promedio de días sin avance en OF abiertas (WIP aging)
    wip_days = [
        days_since(x.get("write_date"), now=today)
        for x in of_open
        if x.get("write_date")
    ]
    avg_wip_aging = (sum(wip_days) / len(wip_days)) if wip_days else 0.0

    # Throughput (OF completadas por día)
    throughput = total_of_completadas / 30.0 if total_of_completadas > 0 else 0.0

    # --- 2. Datos de Calidad (últimos 30 días) ---
    # Alertas creadas
    qa_creadas_30d = sr(
        "quality.alert",
        [("create_date", ">=", fecha_inicio_str)],
        ["id", "create_date"],
    )
    total_qa_creadas = len(qa_creadas_30d)

    # Alertas cerradas
    qa_cerradas_30d = sr(
        "quality.alert",
        [("stage_id", "=", 4), ("write_date", ">=", fecha_inicio_str)],
        ["id"],
    )
    total_qa_cerradas = len(qa_cerradas_30d)

    # % alertas vencidas (>SLA_ALERT_DAYS)
    qa_overdue = sum(
        1
        for x in qa_open
        if days_since(x.get("write_date"), now=today) > SLA_ALERT_DAYS
    )
    pct_qa_overdue = (qa_overdue / len(qa_open) * 100) if len(qa_open) > 0 else 0.0

    # --- 3. Datos de Reparaciones (últimos 30 días) ---
    # Reparaciones creadas
    rep_creadas_30d = (
        sr(
            "repair.order",
            [("create_date", ">=", fecha_inicio_str)],
            ["id", "create_date"],
        )
        if rep_open
        else []
    )
    total_rep_creadas = len(rep_creadas_30d)

    # Reparaciones cerradas
    rep_cerradas_30d = (
        sr(
            "repair.order",
            [("state", "=", "done"), ("write_date", ">=", fecha_inicio_str)],
            ["id", "create_date", "write_date"],
        )
        if rep_open
        else []
    )
    total_rep_cerradas = len(rep_cerradas_30d)

    # % reparaciones vencidas (>SLA_REPAIR_DAYS)
    rep_overdue = sum(
        1
        for x in rep_open
        if days_since(x.get("write_date"), now=today) > SLA_REPAIR_DAYS
    )
    pct_rep_overdue = (rep_overdue / len(rep_open) * 100) if len(rep_open) > 0 else 0.0

    # Ciclo promedio de reparaciones (create_date -> write_date de las cerradas)
    rep_cycle_times = []
    for rec in rep_cerradas_30d:
        if rec.get("create_date") and rec.get("write_date"):
            created = parse_utc(rec["create_date"])
            closed = parse_utc(rec["write_date"])
            if created and closed:
                days_diff = (closed - created).total_seconds() / 86400.0
                rep_cycle_times.append(days_diff)
    avg_rep_cycle_time = (
        (sum(rep_cycle_times) / len(rep_cycle_times)) if rep_cycle_times else 0.0
    )

    # --- 4. HEALTH SCORE (calculado con las ponderaciones) ---
    # SLA OF: combina % cerradas a tiempo (50%) + % WIP on-track (50%)
    sla_of_score = (pct_of_closed_on_time * 0.5) + (pct_wip_on_track * 0.5)

    # WIP aging: penaliza si el promedio supera el umbral
    if avg_wip_aging <= UMBRAL_DIAS_WIP:
        wip_aging_score = 100.0
    else:
        excess_days = avg_wip_aging - UMBRAL_DIAS_WIP
        wip_aging_score = max(0.0, 100.0 - (excess_days * 10))

    # Calidad: inverso del % vencidas
    calidad_score = 100.0 - pct_qa_overdue

    # Reparaciones: inverso del % vencidas
    reparaciones_score = 100.0 - pct_rep_overdue

    # Health Score ponderado
    health_score = (
        (sla_of_score * 0.40)
        + (wip_aging_score * 0.30)
        + (calidad_score * 0.20)
        + (reparaciones_score * 0.10)
    )

    # Interpretación del Health Score
    if health_score >= 80:
        health_status = "✅ EXCELENTE - Sistema operando óptimamente"
    elif health_score >= 60:
        health_status = "⚠️ ACEPTABLE - Requiere monitoreo"
    elif health_score >= 40:
        health_status = "🔶 ATENCIÓN - Necesita mejoras"
    else:
        health_status = "❌ CRÍTICO - Requiere acción inmediata"

    # ===== Construcción del reporte JSON =====
    reporte = {
        "titulo": "Reporte de Manufactura (Producción + Calidad + Reparaciones)",
        "fecha_reporte": today.strftime("%d/%m/%Y"),
        "health_score": {
            "valor": round(health_score, 0),
            "rango": "0-100",
            "status": health_status,
            "justificacion": {
                "sla_of": {
                    "peso": "40%",
                    "of_cerradas_a_tiempo_pct": round(pct_of_closed_on_time, 1),
                    "wip_dentro_umbral_pct": round(pct_wip_on_track, 1),
                    "umbral_dias": UMBRAL_DIAS_WIP,
                    "score": round(sla_of_score, 1),
                },
                "wip_aging": {
                    "peso": "30%",
                    "promedio_dias": round(avg_wip_aging, 1),
                    "umbral_dias": UMBRAL_DIAS_WIP,
                    "score": round(wip_aging_score, 1),
                },
                "calidad": {
                    "peso": "20%",
                    "alertas_vencidas_pct": round(pct_qa_overdue, 1),
                    "sla_dias": SLA_ALERT_DAYS,
                    "score": round(calidad_score, 1),
                },
                "reparaciones": {
                    "peso": "10%",
                    "reparaciones_vencidas_pct": round(pct_rep_overdue, 1),
                    "sla_horas": SLA_REPAIR_HOURS,
                    "score": round(reparaciones_score, 1),
                },
            },
        },
        "kpis_ultimos_30_dias": {
            "produccion": {
                "of_creadas": total_of_creadas,
                "of_completadas": total_of_completadas,
                "pct_on_time": round(pct_of_closed_on_time, 1),
                "lead_time_promedio_dias": round(avg_lead_time, 1),
                "wip_aging_promedio_dias": round(avg_wip_aging, 1),
                "throughput_of_por_dia": round(throughput, 1),
            },
            "calidad": {
                "alertas_creadas": total_qa_creadas,
                "alertas_cerradas": total_qa_cerradas,
                "pct_vencidas": round(pct_qa_overdue, 1),
                "sla_dias": SLA_ALERT_DAYS,
            },
            "reparaciones": {
                "creadas": total_rep_creadas,
                "cerradas": total_rep_cerradas,
                "ciclo_promedio_dias": round(avg_rep_cycle_time, 1),
            },
        },
        "usuarios": [],
    }

    for user_name in sorted(per_user.keys()):
        block = per_user[user_name]
        of = block["OF"]
        qa = block["QA"]
        rep = block["REP"]

        # Validar si el usuario tiene alguna sección con datos
        has_data = len(of) > 0 or len(qa) > 0 or len(rep) > 0

        if not has_data:
            continue

        usuario_data = {"nombre": user_name}

        # ---- OF ----
        if len(of) > 0:
            of_days = [
                days_since(x.get("write_date"), now=today)
                for x in of
                if x.get("write_date")
            ]
            of_avg_stale = (sum(of_days) / len(of_days)) if of_days else 0.0
            of_oldest = max(of_days) if of_days else 0.0

            of_top = top_n_oldest(of, n=5, date_field="write_date")

            top_of_list = []
            for d, rec in of_top:
                prod = rec.get("product_id")
                prod_name = (
                    prod[1]
                    if isinstance(prod, (list, tuple)) and len(prod) == 2
                    else ""
                )
                label = f"{rec.get('name')} — {prod_name} ({rec.get('state')})"
                fecha = fmt_date_field(rec, "write_date")
                rid = rec.get("id")
                link = (
                    f"https://www.pegasus.com.mx/odoo/mrp.production/{rid}?model=mrp.production&resId={rid}"
                    if rid
                    else ""
                )

                top_of_list.append(
                    {
                        "id": rid,
                        "nombre": truncate_text(label, 80),
                        "fecha_actualizacion": fecha,
                        "dias_sin_avance": round(d, 1),
                        "link": link,
                    }
                )

            usuario_data["ordenes_fabricacion"] = {
                "abiertas": len(of),
                "promedio_sin_avance_dias": round(of_avg_stale, 1),
                "sin_avance_mas_antiguo_dias": round(of_oldest, 1),
                "top_5_mas_antiguas": top_of_list,
            }

        # ---- QA ----
        if len(qa) > 0:
            qa_days = [
                days_since(x.get("write_date"), now=today)
                for x in qa
                if x.get("write_date")
            ]
            qa_avg_stale = (sum(qa_days) / len(qa_days)) if qa_days else 0.0
            qa_oldest = max(qa_days) if qa_days else 0.0

            qa_top = top_n_oldest(qa, n=5, date_field="write_date")

            top_qa_list = []
            for d, rec in qa_top:
                label = f"{rec.get('name')} (Alerta Calidad)"
                fecha = fmt_date_field(rec, "write_date")
                rid = rec.get("id")
                link = (
                    f"https://www.pegasus.com.mx/odoo/quality.alert/{rid}?model=quality.alert&resId={rid}"
                    if rid
                    else ""
                )

                top_qa_list.append(
                    {
                        "id": rid,
                        "nombre": truncate_text(label, 80),
                        "fecha_actualizacion": fecha,
                        "dias_sin_avance": round(d, 1),
                        "link": link,
                    }
                )

            usuario_data["alertas_calidad"] = {
                "abiertas": len(qa),
                "promedio_sin_avance_dias": round(qa_avg_stale, 1),
                "sin_avance_mas_antiguo_dias": round(qa_oldest, 1),
                "top_5_mas_antiguas": top_qa_list,
            }

        # ---- REP ----
        if len(rep) > 0:
            rep_days = [
                days_since(x.get("write_date"), now=today)
                for x in rep
                if x.get("write_date")
            ]
            rep_avg_stale = (sum(rep_days) / len(rep_days)) if rep_days else 0.0
            rep_oldest = max(rep_days) if rep_days else 0.0

            rep_top = top_n_oldest(rep, n=5, date_field="write_date")

            top_rep_list = []
            for d, rec in rep_top:
                label = f"{rec.get('name')} (Reparación — {rec.get('state')})"
                fecha = fmt_date_field(rec, "write_date")
                rid = rec.get("id")
                link = (
                    f"https://www.pegasus.com.mx/odoo/repair.order/{rid}?model=repair.order&resId={rid}"
                    if rid
                    else ""
                )

                top_rep_list.append(
                    {
                        "id": rid,
                        "nombre": truncate_text(label, 80),
                        "fecha_actualizacion": fecha,
                        "dias_sin_avance": round(d, 1),
                        "link": link,
                    }
                )

            usuario_data["reparaciones"] = {
                "abiertas": len(rep),
                "promedio_sin_avance_dias": round(rep_avg_stale, 1),
                "sin_avance_mas_antiguo_dias": round(rep_oldest, 1),
                "top_5_mas_antiguas": top_rep_list,
            }

        reporte["usuarios"].append(usuario_data)

    # === Formato JSON lineal ===
    import json

    return {"mensaje": json.dumps(reporte, ensure_ascii=False)}
