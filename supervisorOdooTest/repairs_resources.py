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
def execute_repairs_report(params):
    """
    Ejecutor principal del reporte de manufactura
    """
    try:
        # PASO 1: Cargar credenciales y conectar a Odoo
        odoo_connection = setup_odoo_connection()

        # PASO 2: Generar reporte de manufactura
        result = repairs_report_internal(odoo_connection)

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
    """Calcula días transcurridos desde dt_str hasta now (solo días enteros, sin hora)"""
    if not dt_str:
        return 0
    now = now or datetime.now(TZ)
    dt = parse_utc(dt_str).astimezone(TZ)
    # Comparar solo fechas (sin hora) para evitar diferencias por zona horaria
    return max(0, (now.date() - dt.date()).days)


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


def top_n_oldest(records, n=5, date_field="create_date"):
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
def fmt_date_field(rec, field="create_date"):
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


def repairs_report_internal(odoo_connection, params=None):
    """
    Ejecuta el reporte simplificado de Reparaciones.
    Enfocado solo en órdenes de reparación (repair.order)
    """
    from datetime import timedelta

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

    # Constantes
    SLA_REPAIR_HOURS = 72
    SLA_REPAIR_DAYS = SLA_REPAIR_HOURS / 24.0
    fecha_inicio = today - timedelta(days=30)
    fecha_inicio_str = fecha_inicio.strftime("%Y-%m-%d 00:00:00")

    # ===== REPARACIONES (repair.order) =====
    rep_fields = [
        "id",
        "name",
        "user_id",
        "state",
        "create_date",
        "write_date",
        "priority",
        "sale_order_id",
    ]

    # Reparaciones abiertas en últimos 30 días
    try:
        rep_open = sr(
            "repair.order",
            [
                ("state", "not in", ["done", "cancel"]),
                ("create_date", ">=", fecha_inicio_str),
                ("company_id", "in", [1, 11, 12, 13, 14, 15, 16]),
            ],  # Reparaciones : Nuevo, Confirmado, En reparacion
            rep_fields,
            order="write_date asc",
        )
    except Exception as e:
        print(f"⚠️ Error obteniendo reparaciones: {e}")
        rep_open = []

    # Reparaciones cerradas en últimos 30 días
    try:
        rep_cerradas_30d = sr(
            "repair.order",
            [
                ("state", "not in", ["cancel", "draft", "confirmed", "under_repair"]),
                ("create_date", ">=", fecha_inicio_str),
                ("company_id", "in", [1, 11, 12, 13, 14, 15, 16]),
            ],  # Reparaciones : Reparado (done)
            rep_fields,
            order="write_date asc",
        )
    except Exception:
        rep_cerradas_30d = []
    total_rep_cerradas = len(rep_cerradas_30d)

    # ===== Separar por tipo de reparación =====
    rep_sale = []  # Con orden de venta
    rep_no_sale = []  # Sin orden de venta

    for r in rep_open:
        if r.get("sale_order_id"):
            rep_sale.append(r)
        else:
            rep_no_sale.append(r)

    # ===== Agregación por responsable =====
    users = set()
    for rec in rep_open:
        users.add(get_user_label(rec))
    for rec in rep_cerradas_30d:
        users.add(get_user_label(rec))
    if not users:
        users = {"Sin asignar"}

    per_user = {u: {"REP_SALE": [], "REP_OPEN": [], "REP_CLOSED": []} for u in users}
    for r in rep_sale:
        per_user[get_user_label(r)]["REP_SALE"].append(r)
    for r in rep_no_sale:
        per_user[get_user_label(r)]["REP_OPEN"].append(r)
    for r in rep_cerradas_30d:
        per_user[get_user_label(r)]["REP_CLOSED"].append(r)

    # ===== CÁLCULO DE KPIs GLOBALES =====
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

    # Health Score basado solo en reparaciones
    reparaciones_score = 100.0 - pct_rep_overdue
    health_score = reparaciones_score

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
        "titulo": "Reporte de Reparaciones",
        "fecha_reporte": today.strftime("%d/%m/%Y"),
        "health_score": {
            "valor": round(health_score, 0),
            "rango": "0-100",
            "status": health_status,
            "justificacion": {
                "reparaciones": {
                    "peso": "100%",
                    "reparaciones_vencidas_pct": round(pct_rep_overdue, 1),
                    "sla_horas": SLA_REPAIR_HOURS,
                    "score": round(reparaciones_score, 1),
                },
            },
        },
        "kpis_ultimos_30_dias": {
            "reparaciones": {
                "abiertas_total": len(rep_open),
                "abiertas_con_venta": len(rep_sale),
                "abiertas_sin_venta": len(rep_no_sale),
                "cerradas": total_rep_cerradas,
                "vencidas": rep_overdue,
                "pct_vencidas": round(pct_rep_overdue, 1),
                "ciclo_promedio_dias": round(avg_rep_cycle_time, 1),
                "sla_dias": round(SLA_REPAIR_DAYS, 1),
            },
        },
        "usuarios": [],
    }

    # ===== Por usuario =====
    for user_name in sorted(per_user.keys()):
        block = per_user[user_name]

        user_rep_sale = block["REP_SALE"]
        user_rep_open = block["REP_OPEN"]
        user_rep_closed = block["REP_CLOSED"]
        all_user_repairs = user_rep_sale + user_rep_open

        # Validar si el usuario tiene datos
        if len(all_user_repairs) == 0 and len(user_rep_closed) == 0:
            continue

        usuario_data = {"nombre": user_name}

        # Calcular días sin avance (solo abiertas)
        rep_days = [
            days_since(x.get("create_date"), now=today)
            for x in all_user_repairs
            if x.get("create_date")
        ]
        rep_avg_stale = (sum(rep_days) / len(rep_days)) if rep_days else 0.0
        rep_oldest = max(rep_days) if rep_days else 0.0

        # Top 5 más antiguos (abiertas)
        rep_top = top_n_oldest(all_user_repairs, n=5, date_field="create_date")

        top_rep_list = []
        for d, rec in rep_top:
            tipo = "Con Venta" if rec.get("sale_order_id") else "Sin Venta"
            label = f"{rec.get('name')} ({tipo} — {rec.get('state')})"
            fecha = fmt_date_field(rec, "create_date")
            rid = rec.get("id")
            link = (
                f"https://www.pegasus.com.mx/web#id={rid}&model=repair.order&view_type=form"
                if rid
                else ""
            )

            top_rep_list.append(
                {
                    "id": rid,
                    "nombre": truncate_text(label, 80),
                    "tipo": tipo,
                    "estado": rec.get("state"),
                    "fecha_creacion": fecha,
                    "dias_sin_avance": int(d),
                    "link": link,
                }
            )

        # Calcular ciclo promedio de cerradas (del usuario)
        user_cycle_times = []
        for rec in user_rep_closed:
            if rec.get("create_date") and rec.get("write_date"):
                created = parse_utc(rec["create_date"])
                closed = parse_utc(rec["write_date"])
                if created and closed:
                    days_diff = (closed - created).total_seconds() / 86400.0
                    user_cycle_times.append(days_diff)
        user_avg_cycle = (
            (sum(user_cycle_times) / len(user_cycle_times)) if user_cycle_times else 0.0
        )

        usuario_data["reparaciones"] = {
            "abiertas_total": len(all_user_repairs),
            "abiertas_con_venta": len(user_rep_sale),
            "abiertas_sin_venta": len(user_rep_open),
            "cerradas": len(user_rep_closed),
            "cerradas_ciclo_promedio_dias": round(user_avg_cycle, 1),
            "promedio_sin_avance_dias": int(rep_avg_stale),
            "sin_avance_mas_antiguo_dias": int(rep_oldest),
            "top_5_mas_antiguas_abiertas": top_rep_list,
        }

        reporte["usuarios"].append(usuario_data)

    # === Formato JSON lineal ===
    return {"mensaje": json.dumps(reporte, ensure_ascii=False)}
