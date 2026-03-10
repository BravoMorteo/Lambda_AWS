# ==================================================
# 🔧 FUNCIONES DISPONIBLES
# ==================================================
import json
import xmlrpc.client
import os
import traceback
import xmlrpc.client as xmlrpclib
from datetime import datetime, timedelta, timezone
from collections import defaultdict
from datetime import datetime, timedelta, time, timezone
from dateutil import parser
import os
from zoneinfo import ZoneInfo


def upload_report_to_s3(params):
    try:
        # Importar el módulo de recursos de leads
        import upload_s3_resources as resources

        # Delegar toda la ejecución al servicio
        result = resources.execute_upload_to_s3(params)

        return result

    except Exception as e:
        raise Exception(f"Error ejecutando reporte de leads: {str(e)}")


def leads_information(params):
    try:
        # Importar el módulo de recursos de leads
        import leads_resources as resources

        # Delegar toda la ejecución al servicio
        result = resources.execute_get_leads(params)

        return {"result": result}

    except Exception as e:
        raise Exception(f"Error ejecutando reporte de leads: {str(e)}")


def leads_report(params):
    """
    Función principal de reporte de leads
    Delega toda la lógica a leads_resources
    """
    try:
        # Importar el módulo de recursos de leads
        import leads_resources as resources

        # Delegar toda la ejecución al servicio
        result = resources.execute_leads_report(params)

        return result

    except Exception as e:
        raise Exception(f"Error ejecutando reporte de leads: {str(e)}")


def ping(params):
    """
    Función simple para probar que Lambda está viva.
    """
    nombre = params.get("nombre", "sin nombre")
    return {
        "mensaje": f"Pong 👋 Hola {nombre}, Lambda está viva ({datetime.now().isoformat()})"
    }



# ==================================================
# 🔧 FUNCIONES DE CHATTER
# ==================================================

def get_lead_chatter(params):
    """
    Obtiene los mensajes del chatter de un lead
    """
    try:
        import leads_resources
        import odoo_connect
        import os

        lead_id = params.get("lead_id")
        if not lead_id:
            raise Exception("Falta el parámetro 'lead_id'")

        limit = params.get("limit", 50)
        message_type = params.get("message_type")

        # Configurar conexión (usa ENVIRONMENT del Lambda)
        environment = os.environ.get("ENVIRONMENT", "prod")
        odoo_connection = odoo_connect.setup_odoo_connection(environment)

        # Obtener mensajes
        messages = leads_resources.get_lead_chatter(
            odoo_connection, lead_id, limit, message_type
        )

        return {"success": True, "messages": messages}

    except Exception as e:
        return {"success": False, "error": str(e)}


def add_lead_note_simple(params):
    """
    Agrega una nota simple al chatter de un lead
    """
    try:
        import leads_resources
        import odoo_connect
        import os

        lead_id = params.get("lead_id")
        message = params.get("message")

        if not lead_id or not message:
            raise Exception("Faltan parámetros requeridos: 'lead_id' y 'message'")

        is_internal = params.get("is_internal", True)

        # Configurar conexión (usa ENVIRONMENT del Lambda)
        environment = os.environ.get("ENVIRONMENT", "prod")
        odoo_connection = odoo_connect.setup_odoo_connection(environment)

        # Agregar nota
        message_id = leads_resources.add_lead_note_simple(
            odoo_connection, lead_id, message, is_internal
        )

        return {"success": True, "message_id": message_id}

    except Exception as e:
        return {"success": False, "error": str(e)}


def add_lead_note(params):
    """
    Agrega una nota avanzada al chatter de un lead
    """
    try:
        import leads_resources
        import odoo_connect
        import os

        lead_id = params.get("lead_id")
        message = params.get("message")

        if not lead_id or not message:
            raise Exception("Faltan parámetros requeridos: 'lead_id' y 'message'")

        message_type = params.get("message_type", "comment")
        subtype_xmlid = params.get("subtype_xmlid", "mail.mt_note")

        # Configurar conexión (usa ENVIRONMENT del Lambda)
        environment = os.environ.get("ENVIRONMENT", "prod")
        odoo_connection = odoo_connect.setup_odoo_connection(environment)

        # Agregar nota
        message_id = leads_resources.add_lead_note(
            odoo_connection, lead_id, message, message_type, subtype_xmlid
        )

        return {"success": True, "message_id": message_id}

    except Exception as e:
        return {"success": False, "error": str(e)}


def get_lead_info(params):
    """
    Obtiene información básica de un lead
    """
    try:
        import leads_resources
        import odoo_connect
        import os

        lead_id = params.get("lead_id")
        if not lead_id:
            raise Exception("Falta el parámetro 'lead_id'")

        # Configurar conexión (usa ENVIRONMENT del Lambda)
        environment = os.environ.get("ENVIRONMENT", "prod")
        odoo_connection = odoo_connect.setup_odoo_connection(environment)

        # Obtener info
        lead_info = leads_resources.get_lead_info(odoo_connection, lead_id)

        return {"success": True, "lead": lead_info}

    except Exception as e:
        return {"success": False, "error": str(e)}


# ==================================================
# 🔧 FUNCIONES DE GESTIÓN DE INTENTOS
# ==================================================


def get_lead_last_attempt(params):
    """
    Obtiene el último intento de seguimiento registrado en un lead
    """
    try:
        import leads_resources
        import odoo_connect
        import os

        lead_id = params.get("lead_id")
        if not lead_id:
            raise Exception("Falta el parámetro 'lead_id'")

        search_pattern = params.get("search_pattern", "Intento")

        # Configurar conexión (usa ENVIRONMENT del Lambda)
        environment = os.environ.get("ENVIRONMENT", "prod")
        odoo_connection = odoo_connect.setup_odoo_connection(environment)

        # Obtener último intento
        result = leads_resources.get_lead_last_attempt(
            odoo_connection, lead_id, search_pattern
        )

        return {"success": True, **result}

    except Exception as e:
        return {"success": False, "error": str(e)}


def add_lead_attempt(params):
    """
    Agrega un nuevo intento de seguimiento al lead
    Incrementa automáticamente el número basado en el histórico
    """
    try:
        import leads_resources
        import odoo_connect
        import os

        lead_id = params.get("lead_id")
        if not lead_id:
            raise Exception("Falta el parámetro 'lead_id'")

        max_attempts = params.get("max_attempts", 3)
        message_template = params.get("message_template")
        is_internal = params.get("is_internal", True)

        # Configurar conexión (usa ENVIRONMENT del Lambda)
        environment = os.environ.get("ENVIRONMENT", "dev")
        odoo_connection = odoo_connect.setup_odoo_connection(environment)

        # Agregar intento
        result = leads_resources.add_lead_attempt(
            odoo_connection, lead_id, max_attempts, message_template, is_internal
        )

        return result

    except Exception as e:
        return {"success": False, "error": str(e)}


def search_lead_chatter_by_pattern(params):
    """
    Busca mensajes en el chatter que contengan un texto específico
    """
    try:
        import leads_resources
        import odoo_connect
        import os

        lead_id = params.get("lead_id")
        search_text = params.get("search_text")

        if not lead_id or not search_text:
            raise Exception("Faltan parámetros requeridos: 'lead_id' y 'search_text'")

        limit = params.get("limit", 50)

        # Configurar conexión (usa ENVIRONMENT del Lambda)
        environment = os.environ.get("ENVIRONMENT", "prod")
        odoo_connection = odoo_connect.setup_odoo_connection(environment)

        # Buscar mensajes
        messages = leads_resources.search_lead_chatter_by_pattern(
            odoo_connection, lead_id, search_text, limit
        )

        return {"success": True, "messages": messages, "count": len(messages)}

    except Exception as e:
        return {"success": False, "error": str(e)}


# ==================================================
# 🔧 OTRAS FUNCIONES
# ==================================================


def tickets_report(params):
    """
    Función principal de reporte de tickets
    Delega toda la lógica a tickets_resources
    """
    try:
        # Importar el módulo de recursos de tickets
        import tickets_resources as resources

        # Delegar toda la ejecución al servicio
        result = resources.execute_tickets_report(params)

        return result

    except Exception as e:
        raise Exception(f"Error ejecutando reporte de tickets: {str(e)}")


def manufacture_report(params):
    """
    Función principal de reporte de manufactura
    Delega toda la lógica a manufacture_resources
    """
    try:
        # Importar el módulo de recursos
        import manufacture_resources as resources

        # Delegar toda la ejecución al servicio
        result = resources.execute_manufacture_report(params)

        return result

    except Exception as e:
        raise Exception(f"Error ejecutando reporte de manufactura: {str(e)}")


def leads_reparaciones_report(params):
    """
    Función principal de reporte de lead + Reparaciones
    Delega toda la lógica a leads_reparaciones_resources.py
    """
    try:
        # Importar el módulo de recursos de leads
        import leads_reparaciones_resources as resources

        # Delegar toda la ejecución al servicio
        result = resources.execute_leads_report(params)

        return result

    except Exception as e:
        raise Exception(f"Error ejecutando reporte de manufactura: {str(e)}")


def warehouse_report(params):
    """
    Función principal de reporte de almacen
    Delega toda la lógica a warehouse_resources.py
    """
    try:
        # Importar el módulo de recursos de almacén
        import warehouse_resources as resources

        # Delegar toda la ejecución al servicio
        result = resources.execute_warehouse_report(params)

        return result
    except Exception as e:
        raise Exception(f"Error ejecutando reporte de almacen: {str(e)}")

def repairs_report(params):
    """
    Función principal de reporte de almacen
    Delega toda la lógica a warehouse_resources.py
    """
    try:
        # Importar el módulo de recursos de almacén
        import repairs_resources as resources

        # Delegar toda la ejecución al servicio
        result = resources.execute_repairs_report(params)

        return result
    except Exception as e:
        raise Exception(f"Error ejecutando reporte de almacen: {str(e)}")


# ==================================================
# 🚀 HANDLER GENÉRICO
# ==================================================
def lambda_handler(event, context):
    try:
        body = event.get("body")
        if isinstance(body, str):
            body = json.loads(body or "{}")
        else:
            body = body or {}

        function_name = body.get("function")
        params = body.get("params", {})

        if not function_name:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": "Falta el parámetro 'function'"}),
            }

        # Buscar la función por nombre
        func = globals().get(function_name)
        if not callable(func):
            return {
                "statusCode": 404,
                "body": json.dumps(
                    {"error": f"Función '{function_name}' no encontrada"}
                ),
            }

        # Ejecutar función y devolver resultado
        result = func(params)
        return {"statusCode": 200, "body": json.dumps(result)}

    except Exception as e:
        print("❌ Error:", str(e))
        print(traceback.format_exc())
        return {"statusCode": 500, "body": json.dumps({"error": str(e)})}
