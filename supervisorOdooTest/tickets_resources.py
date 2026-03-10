import os
import re
import json
import xmlrpc.client
from datetime import datetime, timedelta, timezone
from collections import defaultdict
from dateutil import parser
from user_filter import apply_user_exclusion_filter
import odoo_connect
from zoneinfo import ZoneInfo

def extract_content(params):
    """
    Extrae content solo si existe y es válido.
    Zapier-safe: maneja string, list, null, etc.
    """
    if not isinstance(params, dict):
        return None

    if "content" not in params:
        return None

    content = params.get("content")

    # Caso 1: string válido
    if isinstance(content, str) and content.strip():
        return content.strip()

    # Caso 2: lista (Zapier suele mandar arrays)
    if isinstance(content, list):
        for item in content:
            if isinstance(item, str) and item.strip():
                return item.strip()

    # Todo lo demás no es contenido usable
    return None

def execute_tickets_report(params=None):
   
    try:
        odoo_connection = odoo_connect.setup_odoo_connection()
        result = tickets_report_internal(odoo_connection)
        return apply_user_exclusion_filter(result, params)

       
    except Exception as e:
        raise Exception(f"Error en reporte de tickets: {str(e)}") from e

def tickets_report_internal(odoo_connection):
    """
    Genera un reporte de tickets de los últimos 30 días por usuario:
    - Tickets cerrados
    - Tiempo promedio de cierre
    - Cierre más rápido
    - Tickets abiertos actualmente
    - Top 5 tickets abiertos más antiguos
    Cada ticket incluye link directo a Odoo.
    """
    db = odoo_connection["db"]
    uid = odoo_connection["uid"]
    password = odoo_connection["password"]
    models = odoo_connection["models"]

    hoy = datetime.today()
    hace_30_dias = hoy - timedelta(days=30)

    # Crear la fecha con hora al final del día (23:59:59)
    fecha_inicio = datetime.combine(
        hace_30_dias.date(), datetime.max.time()
    ).astimezone(timezone.utc)

    # Convertir al formato que Odoo espera
    fecha_formateada = fecha_inicio.strftime("%Y-%m-%d %H:%M:%S")

    # ===========================
    # 🟩 TICKETS CERRADOS (últimos 30 días)
    # ===========================
    tickets_cerrados = models.execute_kw(
        db,
        uid,
        password,
        "helpdesk.ticket",
        "search_read",
        [
            [
                ("close_date", ">", fecha_formateada),
                ("stage_id.fold", "=", True),
                ("active", "=", True),
                ("team_id", "in", [1, 11, 18]),
                ("company_id", "in", [1, 11, 12, 13, 14, 15, 16]),
            ]
        ],
        {
            "fields": [
                "id",
                "name",
                "user_id",
                "partner_id",
                "create_date",
                "write_date",
                "close_date",
                "tag_ids",
            ]
        },
    )

    # ===========================
    # 🟨 TICKETS ABIERTOS (actuales)
    # ===========================
    tickets_abiertos = models.execute_kw(
        db,
        uid,
        password,
        "helpdesk.ticket",
        "search_read",
        [
            [
                ("create_date", ">", fecha_formateada),
                ("stage_id.fold", "=", False),
                ("active", "=", True),
                ("team_id", "in", [1, 11, 18]),
                ("company_id", "in", [1, 11, 12, 13, 14, 15, 16]),
            ]
        ],
        {
            "fields": [
                "id",
                "name",
                "user_id",
                "partner_id",
                "create_date",
                "close_date",
            ]
        },
    )

    if not tickets_cerrados and not tickets_abiertos:
        return {
            "mensaje": "✅ No se encontraron tickets abiertos ni cerrados en los últimos 30 días."
        }

    grupos_cerrados = defaultdict(list)
    grupos_especiales = defaultdict(list)
    user_ids = {}
    for t in tickets_cerrados:
        user_id = t["user_id"][0] if t["user_id"] else 0
        usuario = t["user_id"][1] if t["user_id"] else "Sin asignar"
        user_ids[usuario] = user_id
        grupos_cerrados[usuario].append(t)
        if any(tag in (70, 62) for tag in t.get("tag_ids", [])):
            grupos_especiales[usuario].append(t)


    grupos_abiertos = defaultdict(list)
    for t in tickets_abiertos:
        # 💡 Si se encuentra el primer user_id vacío, se corta el agrupamiento
        # if not t['user_id']:
        # break
        user_id = t["user_id"][0] if t["user_id"] else 0
        usuario = t["user_id"][1] if t["user_id"] else "Sin asignar"
        user_ids[usuario] = user_id
        grupos_abiertos[usuario].append(t)


    usuarios_ordenados = sorted(
        set(list(grupos_cerrados.keys()) + list(grupos_abiertos.keys())),
        key=lambda u: len(grupos_cerrados.get(u, [])),
        reverse=True,
    )

    # Estructura JSON del reporte
    reporte = {
        "titulo": "Reporte de Tickets (Últimos 30 días)",
        "fecha_reporte": hoy.strftime("%d/%m/%Y"),
        "periodo_dias": 30,
        "usuarios": [],
    }

    for usuario in usuarios_ordenados:
        cerrados = grupos_cerrados.get(usuario, [])
        abiertos = grupos_abiertos.get(usuario, [])
        especiales = grupos_especiales.get(usuario,[])

        # Calcular tiempos de cierre
        tiempos_cierre = []
        for t in cerrados:
            if t.get("create_date") and t.get("close_date"):
                inicio = parser.parse(t["create_date"])
                cierre = parser.parse(t["close_date"])
                duracion = (cierre - inicio).total_seconds() / 86400  # días
                tiempos_cierre.append(duracion)

        promedio = sum(tiempos_cierre) / len(tiempos_cierre) if tiempos_cierre else 0
        rapido = min(tiempos_cierre) if tiempos_cierre else 0

        # Top 5 abiertos más antiguos
        top_abiertos = sorted(abiertos, key=lambda x: x["create_date"] or "")[:5]

        # Construir lista de tickets abiertos más antiguos
        tickets_antiguos = []
        if top_abiertos:
            for t in top_abiertos:
                cliente = t["partner_id"][1] if t["partner_id"] else "Sin cliente"
                fecha = (
                    parser.parse(t["create_date"]).strftime("%d/%m/%Y")
                    if t.get("create_date")
                    else ""
                )
                link = f"https://www.pegasus.com.mx/web#id={t['id']}&model=helpdesk.ticket&view_type=form"
                tickets_antiguos.append(
                    {
                        "id": t["id"],
                        "nombre": t["name"],
                        "cliente": cliente,
                        "fecha_creacion": fecha,
                        "link": link,
                    }
                )

        # Agregar datos del usuario al reporte
        usuario_data = {
            "id_user" : user_ids.get(usuario, 0),
            "nombre": usuario,
            "vacaciones" : query_vacation_days_sum(user_ids.get(usuario, 0)),
            "tickets_especiales": len(especiales),
            "tickets_cerrados": len(cerrados),
            "tickets_abiertos": len(abiertos),
            "tiempo_promedio_cierre_dias": round(promedio, 1),
            "cierre_mas_rapido_dias": round(rapido, 1),
            "top_5_tickets_antiguos": tickets_antiguos,
        }
        reporte["usuarios"].append(usuario_data)

    return {"mensaje": json.dumps(reporte, ensure_ascii=False)}


def query_vacation_days_sum(employee_id: int, days_back: int | None = None) -> float:

    odoo_connection = odoo_connect.setup_odoo_connection()
    # Cambia este valor si quieres otro rango por defecto
    default_days_back = 30
    # Permite sobreescribir el rango desde la llamada
    days_back = default_days_back if days_back is None else days_back

    # Abre sesión con Odoo
    db = odoo_connection["db"]
    uid = odoo_connection["uid"]
    password = odoo_connection["password"]
    models = odoo_connection["models"]

    # 1) Resolver el/los employee_id reales
    employee_ids = []
    employee_record = models.execute_kw(
        db,
        uid,
        password,
        "hr.employee",
        "search_read",
        [[("id", "=", employee_id)]],
        {"fields": ["id"], "limit": 1},
    )
    if employee_record:
        # Si el ID existe como empleado, se usa directo
        employee_ids = [employee_record[0]["id"]]
    else:
        # Si no existe, se intenta buscar por user_id
        employees_by_user = models.execute_kw(
            db,
            uid,
            password,
            "hr.employee",
            "search_read",
            [[("user_id", "=", employee_id)]],
            {"fields": ["id"]},
        )
        if employees_by_user:
            employee_ids = [emp["id"] for emp in employees_by_user]

    # 2) Detectar campos disponibles en hr.leave
    leave_fields = models.execute_kw(
        db,
        uid,
        password,
        "hr.leave",
        "fields_get",
        [],
        {"attributes": ["string", "type"]},
    )

    # Campos de fecha / datetime
    date_fields = [
        name
        for name, meta in leave_fields.items()
        if meta.get("type") in {"date", "datetime"}
    ]

    # Campos relacionados con vacaciones y futuros
    holiday_fields = [name for name in leave_fields.keys() if "holiday" in name]
    future_fields = [name for name in leave_fields.keys() if "future" in name]

    # Campos mínimos necesarios para el cálculo
    fields_to_read = [
        "id",
        "name",
        "number_of_days",
        "user_id",
        "holiday_status_id",
        "state",
    ]
    fields_to_read.extend(date_fields)
    fields_to_read.extend(holiday_fields)
    fields_to_read.extend(future_fields)
    fields_to_read = list(dict.fromkeys(fields_to_read))

    # 3) Construir rango de fechas
    local_tz = ZoneInfo("America/Mexico_City")
    now_local = datetime.now(local_tz)
    start_local = datetime.combine(
        (now_local - timedelta(days=days_back)).date(),
        datetime.min.time(),
        tzinfo=local_tz,
    )
    end_local = datetime.combine(
        now_local.date(),
        datetime.max.time().replace(microsecond=0),
        tzinfo=local_tz,
    )
    start_utc = start_local.astimezone(ZoneInfo("UTC"))
    end_utc = end_local.astimezone(ZoneInfo("UTC"))

    preferred_date_field = "date_from"

     # 4) Buscar solicitudes de vacaciones por employee_id
    leaves_domain = [("employee_id", "in", employee_ids or [employee_id])]
    # Tipos de permiso permitidos (ajusta esta lista cuando lo necesites)
    allowed_holiday_status_ids = [14, 3, 4]
    leaves_domain.append(("holiday_status_id", "in", allowed_holiday_status_ids))
    if preferred_date_field in leave_fields:
        leaves_domain.extend(
            [
                (preferred_date_field, ">=", start_utc.strftime("%Y-%m-%d %H:%M:%S")),
                (preferred_date_field, "<=", end_utc.strftime("%Y-%m-%d %H:%M:%S")),
            ]
        )

    leaves = models.execute_kw(
        db,
        uid,
        password,
        "hr.leave",
        "search_read",
        [leaves_domain],
        {
            "fields": fields_to_read,
        },
    )

    # 5) Sumar solicitudes en estados válidos (incluye rechazadas para igualar Odoo)
    valid_states = {"validate", "validate1", "refuse"}
    valid_leaves = [leave for leave in leaves if leave.get("state") in valid_states]
    total_days = sum(leave.get("number_of_days") or 0 for leave in valid_leaves)

    return float(total_days)
