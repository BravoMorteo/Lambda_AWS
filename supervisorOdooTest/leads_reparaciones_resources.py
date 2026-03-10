import os
import json
import xmlrpc.client
from datetime import datetime, timedelta, timezone
from collections import defaultdict
from dateutil import parser
import odoo_connect
from user_filter import apply_user_exclusion_filter


def execute_leads_report(params):
    """
    Ejecutor principal del reporte de leads
    """
    try:
        # PASO 1: Cargar credenciales y conectar a Odoo
        odoo_connection = odoo_connect.setup_odoo_connection()

        # PASO 2: Generar reporte de leads
        result = leads_report_internal(odoo_connection)

        # PASO 3: Generar filtrado por usuario
        return apply_user_exclusion_filter(result, params)

    except Exception as e:
        raise Exception(f"Error en reporte de leads: {str(e)}")


# Las funciones setup_odoo_connection() y load_environment_variables()
# ahora están centralizadas en odoo_connect.py


def leads_report_internal(odoo_connection):
    """
    🔹 Reporte unificado de Leads y Oportunidades activas (versión A+B optimizada con links)
    - Lógica validada de la versión A (filtro, top y cálculo correcto)
    - Estructura ampliada de la versión B (ganadas, perdidas, montos)
    - Incluye links directos a Odoo en los Top 5
    - Salida HTML lista para Telegram, Zapier o dashboards
    """
    db = odoo_connection["db"]
    uid = odoo_connection["uid"]
    password = odoo_connection["password"]
    models = odoo_connection["models"]

    hoy = datetime.today()
    hace_60_dias = hoy - timedelta(days=60)
    fmt = "%Y-%m-%d %H:%M:%S"

    # === Consulta maestra de Leads ===
    leads = models.execute_kw(
        db,
        uid,
        password,
        "crm.lead",
        "search_read",
        [
            [
                ("active", "=", True),
                ("write_date", ">=", hace_60_dias.strftime("%Y-%m-%d")),
            ]
        ],
        {
            "fields": [
                "id",
                "name",
                "type",
                "user_id",
                "stage_id",
                "expected_revenue",
                "active",
                "date_last_stage_update",
                "date_closed",
                "won_status",
                "probability",
                "write_date",
                "date_conversion",
                "create_date",
            ]
        },
    )

    # === Consulta de Reparaciones ===
    # Obtener reparaciones abiertas con sale_order_id (relacionadas a ventas)
    try:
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
        reparaciones = models.execute_kw(
            db,
            uid,
            password,
            "repair.order",
            "search_read",
            [
                [
                    ("state", "not in", ["done", "cancel"]),
                    ("sale_order_id", "!=", False),
                    ("sale_order_id.state", "in", ["draft", "sent"]),
                ]
            ],
            {"fields": rep_fields, "order": "write_date asc"},
        )
    except Exception as e:
        # Si el modelo no existe o hay error, usar lista vacía
        reparaciones = []

    if not leads and not reparaciones:
        return {
            "mensaje": "✅ No hay leads, oportunidades ni reparaciones activas en los últimos 60 días."
        }

    # === Agrupar por usuario ===
    usuarios = defaultdict(
        lambda: {
            "opps_activas": [],
            "opps_ganadas": [],
            "opps_perdidas": [],
            "leads_convertidos": [],
            "leads_activas": [],
            "leads_perdidos": [],
            "reparaciones": [],
        }
    )

    for l in leads:
        usuario = l["user_id"][1] if l["user_id"] else "Sin asignar"
        tipo = l.get("type", "")
        status = l.get("won_status")
        activo = l.get("active", True)  # Booleano (True/False)
        stage_id = l["stage_id"][0] if l.get("stage_id") else None  # ← ID numérico
        etapa = l["stage_id"][1] if l.get("stage_id") else "Sin etapa"
        # Usar write_date para calcular días sin avance y para Top 5
        fecha_update = parser.parse(l["write_date"]) if l.get("write_date") else hoy
        dias_sin_avance = (hoy.date() - fecha_update.date()).days
        monto = l.get("expected_revenue") or 0
        date_conversion = l.get("date_conversion")
        write_date = l.get("write_date")
        probability = l.get("probability")

        for campo in ["write_date", "date_conversion", "create_date"]:
            if isinstance(l.get(campo), str):
                try:
                    l[campo] = datetime.strptime(l[campo], fmt)
                except ValueError:
                    l[campo] = None

        write_date = l.get("write_date")
        date_conversion = l.get("date_conversion")

        if tipo == "opportunity":
            if activo and date_conversion and date_conversion >= hace_60_dias:
                usuarios[usuario]["leads_convertidos"].append(
                    (l["id"], l["name"], monto, etapa, fecha_update)
                )
            if activo and stage_id == 9:
                usuarios[usuario]["opps_ganadas"].append(
                    (l["id"], l["name"], monto, etapa, fecha_update)
                )
            elif stage_id == 11 and write_date and write_date >= hace_60_dias:
                usuarios[usuario]["opps_perdidas"].append(
                    (l["id"], l["name"], monto, etapa, fecha_update)
                )
            elif activo:
                usuarios[usuario]["opps_activas"].append(
                    (l["id"], l["name"], etapa, dias_sin_avance, fecha_update)
                )
        else:
            # Leads perdidos: activos con stage_id=11 y probability=0
            if stage_id == 11 and probability == 0:
                usuarios[usuario]["leads_perdidos"].append(
                    (l["id"], l["name"], monto, etapa, fecha_update)
                )
            else:
                usuarios[usuario]["leads_activas"].append(
                    (l["id"], l["name"], etapa, dias_sin_avance, fecha_update)
                )

    # === Procesar Reparaciones ===
    for rep in reparaciones:
        usuario = rep["user_id"][1] if rep.get("user_id") else "Sin asignar"
        fecha_update = parser.parse(rep["write_date"]) if rep.get("write_date") else hoy
        usuarios[usuario]["reparaciones"].append(
            (
                rep["id"],
                rep["name"],
                rep.get("state", ""),
                rep.get("priority", ""),
                fecha_update,
            )
        )

    # === Construir salida JSON ===
    reporte = {
        "titulo": "Reporte de Leads y Oportunidades Activas",
        "fecha_reporte": hoy.strftime("%d/%m/%Y"),
        "periodo_dias": 60,
        "usuarios": [],
    }

    # Ordenar usuarios alfabéticamente por nombre
    for usuario, data in sorted(usuarios.items(), key=lambda x: x[0]):
        opps = data["opps_activas"]
        leads_act = data["leads_activas"]
        ganadas = data["opps_ganadas"]
        perdidas = data["opps_perdidas"]
        leads_perdidos = data["leads_perdidos"]
        leads_convertidos = data["leads_convertidos"]

        total_activos = len(opps) + len(leads_act)

        usuario_data = {"nombre": usuario, "total_oportunidades_leads": total_activos}

        # === OPORTUNIDADES ===
        if opps or ganadas or perdidas:
            total_act_opps = len(opps)
            total_ganadas = len(ganadas)
            total_perdidas = len(perdidas)
            monto_ganadas = sum(m for _, _, m, _, _ in ganadas)
            monto_perdidas = sum(m for _, _, m, _, _ in perdidas)
            prom_opps = (
                round(sum(d for _, _, _, d, _ in opps) / len(opps), 1) if opps else 0
            )
            max_opps = max((d for _, _, _, d, _ in opps), default=0)

            # Top 5 más antiguos (según write_date)
            top5_opps = sorted(opps, key=lambda x: x[4])[:5]

            top_oportunidades = []
            if top5_opps:
                for id_lead, name, etapa, _, fecha in top5_opps:
                    link = f"https://www.pegasus.com.mx/web#id={id_lead}&model=crm.lead&view_type=form"
                    top_oportunidades.append(
                        {
                            "id": id_lead,
                            "nombre": name,
                            "etapa": etapa,
                            "fecha_actualizacion": fecha.strftime("%d/%m/%Y"),
                            "link": link,
                        }
                    )

            usuario_data["oportunidades"] = {
                "activas": total_act_opps,
                "ganadas": total_ganadas,
                "ganadas_monto": round(monto_ganadas, 2),
                "perdidas": total_perdidas,
                "perdidas_monto": round(monto_perdidas, 2),
                "promedio_sin_avance_dias": prom_opps,
                "sin_avance_mas_antiguo_dias": round(max_opps, 1),
                "top_5_mas_antiguos": top_oportunidades,
            }

        # === LEADS ===
        if leads_act:
            total_leads_convertidos = len(leads_convertidos)
            total_leads_perdidos = len(leads_perdidos)
            total_act_leads = len(leads_act)
            prom_leads = round(
                sum(d for _, _, _, d, _ in leads_act) / len(leads_act), 1
            )
            max_leads = max((d for _, _, _, d, _ in leads_act), default=0)
            # Top 5 más antiguos (según write_date)
            top5_leads = sorted(leads_act, key=lambda x: x[4])[:5]

            top_leads_list = []
            if top5_leads:
                for id_lead, name, etapa, _, fecha in top5_leads:
                    link = f"https://www.pegasus.com.mx/web#id={id_lead}&model=crm.lead&view_type=form"
                    top_leads_list.append(
                        {
                            "id": id_lead,
                            "nombre": name,
                            "etapa": etapa,
                            "fecha_actualizacion": fecha.strftime("%d/%m/%Y"),
                            "link": link,
                        }
                    )

            usuario_data["leads"] = {
                "activos": total_act_leads,
                "convertidos": total_leads_convertidos,
                "perdidos": total_leads_perdidos,
                "promedio_sin_avance_dias": prom_leads,
                "sin_avance_mas_antiguo_dias": round(max_leads, 1),
                "top_5_mas_antiguos": top_leads_list,
            }

        # === REPARACIONES ===
        reps = data["reparaciones"]
        if reps:
            total_reps = len(reps)
            # Calcular días sin avance basado en write_date
            dias_reps = [(hoy.date() - fecha.date()).days for _, _, _, _, fecha in reps]
            prom_reps = round(sum(dias_reps) / len(dias_reps), 1) if dias_reps else 0
            max_reps = max(dias_reps, default=0)

            # Top 5 más antiguos (según última actualización)
            top5_reps = sorted(reps, key=lambda x: x[4])[:5]

            top_reparaciones_list = []
            if top5_reps:
                for id_rep, name, state, priority, fecha in top5_reps:
                    link = f"https://www.pegasus.com.mx/odoo/repair.order/{id_rep}?model=repair.order&resId={id_rep}"
                    top_reparaciones_list.append(
                        {
                            "id": id_rep,
                            "nombre": f"{name} (Estado: {state})",
                            "estado": state,
                            "prioridad": priority,
                            "fecha_actualizacion": fecha.strftime("%d/%m/%Y"),
                            "link": link,
                        }
                    )

            usuario_data["reparaciones"] = {
                "abiertas": total_reps,
                "promedio_sin_avance_dias": prom_reps,
                "sin_avance_mas_antiguo_dias": round(max_reps, 1),
                "top_5_mas_antiguas": top_reparaciones_list,
            }

        reporte["usuarios"].append(usuario_data)

    # === Formato JSON lineal ===
    return {"mensaje": json.dumps(reporte, ensure_ascii=False)}
