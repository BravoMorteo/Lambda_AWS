#!/usr/bin/env python3
"""
Leads Resources - Sistema de reportes de leads y oportunidades
Generación de reportes de leads con análisis por usuario
"""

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

    # === Consulta maestra ===
    leads = models.execute_kw(
        db,
        uid,
        password,
        "crm.lead",
        "search_read",
        [
            [
                "|",
                ("active", "=", True),
                ("active", "=", False),
                ("date_last_stage_update", ">=", hace_60_dias.strftime("%Y-%m-%d")),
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

    if not leads:
        return {
            "mensaje": "✅ No hay leads ni oportunidades activas en los últimos 60 días."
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
        }
    )

    for l in leads:
        usuario = l["user_id"][1] if l["user_id"] else "Sin asignar"
        tipo = l.get("type", "")
        status = l.get("won_status")
        activo = l.get("active", True)  # Booleano (True/False)
        stage_id = l["stage_id"][0] if l.get("stage_id") else None  # ← ID numérico
        etapa = l["stage_id"][1] if l.get("stage_id") else "Sin etapa"
        fecha_update = (
            parser.parse(l["date_last_stage_update"])
            if l.get("date_last_stage_update")
            else hoy
        )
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
            if (
                (not activo)
                and probability == 0
                and write_date
                and write_date >= hace_60_dias
            ):
                usuarios[usuario]["leads_perdidos"].append(
                    (l["id"], l["name"], monto, etapa, fecha_update)
                )
            else:
                usuarios[usuario]["leads_activas"].append(
                    (l["id"], l["name"], etapa, dias_sin_avance, fecha_update)
                )

    # === Construir salida JSON ===
    reporte = {
        "titulo": "Reporte de Leads y Oportunidades Activas",
        "fecha_reporte": hoy.strftime("%d/%m/%Y"),
        "periodo_dias": 60,
        "usuarios": [],
    }

    for usuario, data in usuarios.items():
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

            # Top 5 más antiguos (según última actualización)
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

        reporte["usuarios"].append(usuario_data)

    # === Formato JSON lineal ===
    return {"mensaje": json.dumps(reporte, ensure_ascii=False)}


def execute_get_leads(params):
    """
    Ejecutor principal del reporte de leads
    """
    try:
        # PASO 1: Obtener environment de las variables de entorno
        environment = os.environ.get("ENVIRONMENT", "dev").lower()

        # PASO 2: Cargar credenciales y conectar a Odoo según el ambiente
        if environment == "prod":
            odoo_connection = odoo_connect.setup_odoo_connection("prod")
        else:
            odoo_connection = odoo_connect.setup_odoo_connection("dev")

        # PASO 3: Generar reporte de leads
        result = get_leads(odoo_connection, environment)

        # PASO 4: Generar filtrado por usuario
        return result

    except Exception as e:
        raise Exception(f"Error en reporte de leads: {str(e)}")


def get_leads(odoo_connection, environment="dev"):
    db = odoo_connection["db"]
    uid = odoo_connection["uid"]
    password = odoo_connection["password"]
    models = odoo_connection["models"]

    # Determinar el dominio de búsqueda según el ambiente
    if environment == "prod":
        # Producción: Leads (no oportunidades) creados en los últimos 60 días
        # que solo tengan el comentario inicial "Lead/oportunidad creada"
        hoy = datetime.today()
        hace_60_dias = hoy - timedelta(days=60)

        print(
            f"🔍 Buscando leads desde {hace_60_dias.strftime('%Y-%m-%d')} hasta {hoy.strftime('%Y-%m-%d')}"
        )

        # Buscar leads con type='lead' creados en últimos 60 días
        # OPTIMIZACIÓN: Limitar a 100 leads más recientes para evitar timeout
        domain = [
            ("create_date", ">=", hace_60_dias.strftime("%Y-%m-%d")),
            ("type", "=", "lead"),  # Solo leads, no oportunidades
            ("active", "=", True),
        ]

        # Obtener leads (limitado a 100 para evitar timeout)
        all_leads = models.execute_kw(
            db,
            uid,
            password,
            "crm.lead",
            "search_read",
            [domain],
            {
                "fields": [
                    "id",
                    "name",
                    "type",
                    "partner_name",
                    "phone",
                    "email_from",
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
                    "message_ids",  # IDs de mensajes del chatter
                ],
                "limit": 100,  # Limitar para evitar timeout
                "order": "create_date desc",  # Más recientes primero
            },
        )

        print(f"📊 Total de leads encontrados con filtros básicos: {len(all_leads)}")

        # Obtener IDs de todos los leads
        lead_ids = [lead["id"] for lead in all_leads]

        if not lead_ids:
            print("⚠️ No se encontraron leads con los filtros básicos")
            return []

        # OPTIMIZACIÓN: Obtener todos los mensajes de una sola vez
        # Buscar leads que tengan exactamente 1 mensaje con "Lead/oportunidad creada"
        all_messages = models.execute_kw(
            db,
            uid,
            password,
            "mail.message",
            "search_read",
            [
                [
                    ("model", "=", "crm.lead"),
                    ("res_id", "in", lead_ids),
                    ("message_type", "=", "notification"),
                ]
            ],
            {"fields": ["res_id", "body"]},
        )

        print(f"📨 Total de mensajes encontrados: {len(all_messages)}")

        # Contar mensajes por lead
        message_count = {}
        leads_with_initial_message = set()

        for msg in all_messages:
            res_id = msg["res_id"]
            message_count[res_id] = message_count.get(res_id, 0) + 1

            # Verificar si contiene el mensaje inicial
            # En Odoo, el mensaje inicial puede ser:
            # - "Hay un nuevo lead para el equipo"
            # - "Lead/oportunidad creada"
            body = msg.get("body", "")
            if (
                "Hay un nuevo lead" in body
                or "Lead/oportunidad creada" in body
                or "nuevo lead para el equipo" in body.lower()
            ):
                leads_with_initial_message.add(res_id)

        print(f"📋 Leads con mensaje inicial: {len(leads_with_initial_message)}")
        print(f"📊 Distribución de mensajes: {dict(list(message_count.items())[:5])}")

        # Filtrar leads que tienen 1-2 mensajes (sin seguimiento real)
        # y tienen el mensaje inicial
        leads = [
            lead
            for lead in all_leads
            if message_count.get(lead["id"], 0) <= 2  # Máximo 2 mensajes automáticos
            and lead["id"] in leads_with_initial_message
        ]

        print(f"✅ Leads finales (máximo 2 mensajes): {len(leads)}")

        return leads
    else:
        # Desarrollo: IDs específicos para testing
        id_list = [31697, 31698, 31699, 31700, 31724, 31727, 31729, 31731]
        domain = [["id", "in", id_list]]

        leads = models.execute_kw(
            db,
            uid,
            password,
            "crm.lead",
            "search_read",
            [domain],
            {
                "fields": [
                    "id",
                    "name",
                    "type",
                    "partner_name",
                    "phone",
                    "email_from",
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

        return leads

        return leads


# ============================================
# FUNCIONES DE CHATTER PARA LEADS
# ============================================


def get_lead_chatter(odoo_connection, lead_id, limit=50, message_type=None):
    """
    Obtiene los mensajes del chatter de un lead/oportunidad

    Args:
        odoo_connection: Diccionario con la conexión a Odoo
        lead_id: ID del lead (int o str)
        limit: Número máximo de mensajes a obtener (default: 50)
        message_type: Tipo de mensaje a filtrar ('comment', 'notification', 'email', None para todos)

    Returns:
        Lista de mensajes con sus detalles
    """
    models = odoo_connection["models"]
    db = odoo_connection["db"]
    uid = odoo_connection["uid"]
    password = odoo_connection["password"]

    # Asegurar que lead_id sea entero
    lead_id = int(lead_id) if isinstance(lead_id, str) else lead_id

    # Construir dominio de búsqueda
    domain = [("model", "=", "crm.lead"), ("res_id", "=", lead_id)]

    if message_type:
        domain.append(("message_type", "=", message_type))

    # Obtener mensajes
    messages = models.execute_kw(
        db,
        uid,
        password,
        "mail.message",
        "search_read",
        [domain],
        {
            "fields": [
                "id",
                "date",
                "author_id",
                "email_from",
                "subject",
                "body",
                "message_type",
                "subtype_id",
                "record_name",
            ],
            "order": "date desc",
            "limit": limit,
        },
    )

    return messages


def add_lead_note(
    odoo_connection,
    lead_id,
    message,
    message_type="comment",
    subtype_xmlid="mail.mt_note",
):
    """
    Agrega una nota o comentario al chatter de un lead

    Args:
        odoo_connection: Diccionario con la conexión a Odoo
        lead_id: ID del lead (int o str)
        message: Contenido del mensaje (puede incluir HTML)
        message_type: Tipo de mensaje ('comment', 'notification', 'email')
        subtype_xmlid: Subtipo del mensaje
            - 'mail.mt_note' para notas internas
            - 'mail.mt_comment' para comentarios públicos

    Returns:
        ID del mensaje creado
    """
    models = odoo_connection["models"]
    db = odoo_connection["db"]
    uid = odoo_connection["uid"]
    password = odoo_connection["password"]

    # Asegurar que lead_id sea entero
    lead_id = int(lead_id) if isinstance(lead_id, str) else lead_id

    # Obtener el subtype_id usando search en vez de xmlid_to_res_id
    try:
        # Buscar el mail.message.subtype por module y name
        module, name = (
            subtype_xmlid.split(".")
            if "." in subtype_xmlid
            else ("mail", subtype_xmlid)
        )

        subtype_ids = models.execute_kw(
            db,
            uid,
            password,
            "mail.message.subtype",
            "search",
            [[["name", "=", name]]],
            {"limit": 1},
        )

        subtype_id = subtype_ids[0] if subtype_ids else None
    except Exception as e:
        print(f"⚠️ Error obteniendo subtype_id para {subtype_xmlid}: {e}")
        subtype_id = None

    # Crear el mensaje
    message_data = {
        "model": "crm.lead",
        "res_id": lead_id,
        "body": message,
        "message_type": message_type,
    }

    if subtype_id:
        message_data["subtype_id"] = subtype_id

    message_id = models.execute_kw(
        db,
        uid,
        password,
        "mail.message",
        "create",
        [message_data],
    )

    return message_id


def add_lead_note_simple(odoo_connection, lead_id, message, is_internal=True):
    """
    Versión simplificada para agregar notas al chatter

    Args:
        odoo_connection: Diccionario con la conexión a Odoo
        lead_id: ID del lead (int o str)
        message: Contenido del mensaje (texto plano o HTML)
        is_internal: Si es True, crea nota interna; si es False, comentario público

    Returns:
        ID del mensaje creado
    """
    # Asegurar que lead_id sea entero
    lead_id = int(lead_id) if isinstance(lead_id, str) else lead_id

    subtype = "mail.mt_note" if is_internal else "mail.mt_comment"
    return add_lead_note(odoo_connection, lead_id, message, subtype_xmlid=subtype)


def get_lead_info(odoo_connection, lead_id):
    """
    Obtiene información básica de un lead

    Args:
        odoo_connection: Diccionario con la conexión a Odoo
        lead_id: ID del lead (int o str)

    Returns:
        Diccionario con información del lead
    """
    models = odoo_connection["models"]
    db = odoo_connection["db"]
    uid = odoo_connection["uid"]
    password = odoo_connection["password"]

    # Asegurar que lead_id sea entero
    lead_id = int(lead_id) if isinstance(lead_id, str) else lead_id
    password = odoo_connection["password"]

    lead = models.execute_kw(
        db,
        uid,
        password,
        "crm.lead",
        "read",
        [lead_id],
        {"fields": ["id", "name", "partner_id", "user_id", "stage_id", "type"]},
    )

    return lead[0] if lead else None


# ============================================
# FUNCIONES DE GESTIÓN DE INTENTOS/RECORDATORIOS
# ============================================


def get_lead_last_attempt(
    odoo_connection,
    lead_id,
    search_pattern="Intento",
    mark_as_lost_on_max=True,
    max_attempts=3,
):
    """
    Obtiene el último número de intento registrado en el chatter de un lead
    Si detecta que ya se alcanzaron 3 intentos, marca el lead como Perdido (stage_id=11)

    Args:
        odoo_connection: Diccionario con la conexión a Odoo
        lead_id: ID del lead (int o str)
        search_pattern: Patrón de búsqueda en el mensaje (default: "Intento")
        mark_as_lost_on_max: Si es True, marca como perdido cuando se alcanza max_attempts (default: True)
        max_attempts: Número máximo de intentos antes de marcar como perdido (default: 3)

    Returns:
        Dict con:
        - attempt_number: Número del último intento (0 si no hay intentos)
        - last_message: Contenido del último mensaje con intento
        - total_attempts: Total de mensajes que contienen el patrón
        - marked_as_lost: True si se marcó como Perdido (stage_id=11)
    """
    import re

    # Asegurar que lead_id sea entero
    lead_id = int(lead_id) if isinstance(lead_id, str) else lead_id

    models = odoo_connection["models"]
    db = odoo_connection["db"]
    uid = odoo_connection["uid"]
    password = odoo_connection["password"]

    # Buscar mensajes que contengan el patrón de intento
    messages = models.execute_kw(
        db,
        uid,
        password,
        "mail.message",
        "search_read",
        [
            [
                ("model", "=", "crm.lead"),
                ("res_id", "=", lead_id),
                ("body", "ilike", search_pattern),
            ]
        ],
        {"fields": ["body", "date"], "order": "date desc"},
    )

    if not messages:
        return {
            "attempt_number": 0,
            "last_message": None,
            "total_attempts": 0,
            "marked_as_lost": False,
        }

    # Extraer números de todos los mensajes de intento
    attempt_numbers = []
    for msg in messages:
        body = msg.get("body", "")
        # Buscar patrones como "Intento 1", "Intento 2", etc.
        matches = re.findall(r"Intento\s+(\d+)", body, re.IGNORECASE)
        if matches:
            attempt_numbers.extend([int(n) for n in matches])

    max_attempt = max(attempt_numbers) if attempt_numbers else 0

    # Si ya se alcanzó el máximo de intentos, marcar como Perdido
    marked_as_lost = False
    if mark_as_lost_on_max and max_attempt >= max_attempts:
        try:
            # Verificar si ya está marcado como perdido para evitar duplicados
            lead_info = models.execute_kw(
                db,
                uid,
                password,
                "crm.lead",
                "read",
                [lead_id],
                {"fields": ["stage_id"]},
            )

            if lead_info:
                current_stage = lead_info[0].get("stage_id")
                stage_id = (
                    current_stage[0]
                    if isinstance(current_stage, list)
                    else current_stage
                )

                # Solo marcar si no está ya en stage_id=11
                if stage_id != 11:
                    # Actualizar stage_id a 11 (Perdido)
                    models.execute_kw(
                        db,
                        uid,
                        password,
                        "crm.lead",
                        "write",
                        [[lead_id], {"stage_id": 11}],
                    )
                    marked_as_lost = True

                    # Agregar nota informando que se marcó como perdido
                    lost_message = (
                        f"❌ Lead marcado como Perdido automáticamente "
                        f"después de {max_attempts} intentos sin respuesta."
                    )
                    add_lead_note_simple(
                        odoo_connection, lead_id, lost_message, is_internal=True
                    )

                    print(
                        f"✅ Lead {lead_id} marcado como Perdido (stage_id=11) - {max_attempt} intentos detectados"
                    )
                else:
                    print(
                        f"ℹ️ Lead {lead_id} ya está marcado como Perdido (stage_id=11)"
                    )
        except Exception as e:
            print(f"⚠️ Error al marcar lead {lead_id} como Perdido: {e}")

    return {
        "attempt_number": max_attempt,
        "last_message": messages[0].get("body", "") if messages else None,
        "total_attempts": len(messages),
        "marked_as_lost": marked_as_lost,
    }


def add_lead_attempt(
    odoo_connection, lead_id, max_attempts=3, message_template=None, is_internal=True
):
    """
    Agrega un intento de seguimiento al lead
    Incrementa automáticamente el número de intento basado en el histórico

    Args:
        odoo_connection: Diccionario con la conexión a Odoo
        lead_id: ID del lead (int o str)
        max_attempts: Número máximo de intentos permitidos (default: 3)
        message_template: Plantilla del mensaje. Usar {attempt} para el número de intento
                         Default: "Intento {attempt} de seguimiento - {date}"
        is_internal: Si es nota interna (True) o comentario público (False)

    Returns:
        Dict con:
        - success: True si se agregó el intento
        - attempt_number: Número del intento agregado
        - message_id: ID del mensaje creado
        - max_reached: True si se alcanzó el máximo de intentos
        - should_stop: True si ya no se deben hacer más intentos
    """
    from datetime import datetime

    # Asegurar que lead_id sea entero
    lead_id = int(lead_id) if isinstance(lead_id, str) else lead_id

    # Obtener último intento
    last_attempt_info = get_lead_last_attempt(odoo_connection, lead_id)
    current_attempt = last_attempt_info["attempt_number"]
    next_attempt = current_attempt + 1

    # Verificar si ya se alcanzó el máximo
    if current_attempt >= max_attempts:
        return {
            "success": False,
            "attempt_number": current_attempt,
            "message_id": None,
            "max_reached": True,
            "should_stop": True,
            "message": f"Ya se alcanzó el máximo de {max_attempts} intentos",
        }

    # Crear mensaje
    if message_template is None:
        message_template = "🔔 Intento {attempt} de seguimiento - {date}"

    message = message_template.format(
        attempt=next_attempt, date=datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )

    # Agregar nota al chatter
    message_id = add_lead_note_simple(odoo_connection, lead_id, message, is_internal)

    return {
        "success": True,
        "attempt_number": next_attempt,
        "message_id": message_id,
        "max_reached": next_attempt >= max_attempts,
        "should_stop": next_attempt >= max_attempts,
        "message": f"Intento {next_attempt} de {max_attempts} registrado",
    }


def search_lead_chatter_by_pattern(odoo_connection, lead_id, search_text, limit=50):
    """
    Busca mensajes en el chatter que contengan un texto específico

    Args:
        odoo_connection: Diccionario con la conexión a Odoo
        lead_id: ID del lead (int o str)
        search_text: Texto a buscar en los mensajes
        limit: Número máximo de mensajes a retornar

    Returns:
        Lista de mensajes que coinciden con el patrón
    """
    models = odoo_connection["models"]
    db = odoo_connection["db"]
    uid = odoo_connection["uid"]
    password = odoo_connection["password"]

    # Asegurar que lead_id sea entero
    lead_id = int(lead_id) if isinstance(lead_id, str) else lead_id

    messages = models.execute_kw(
        db,
        uid,
        password,
        "mail.message",
        "search_read",
        [
            [
                ("model", "=", "crm.lead"),
                ("res_id", "=", lead_id),
                ("body", "ilike", search_text),  # Búsqueda case-insensitive
            ]
        ],
        {
            "fields": ["id", "date", "author_id", "body", "message_type"],
            "order": "date desc",
            "limit": limit,
        },
    )

    return messages
