"""
AWS Lambda Handler - AI Bridge
================================
Handler genérico que rutea requests a servicios específicos.

✅ FUNCIONES PRINCIPALES (S3 PURO - RECOMENDADAS):
    - detectar_correos_s3: Detectar correos nuevos (con índice S3 permanente)
    - obtener_historial_thread_s3: Obtener historial de thread (desde S3)
    - indexar_correos_historicos_s3: 🗂️ Indexar TODOS los correos históricos (ejecutar UNA VEZ)
    - enviar_email_aws: Enviar email con AWS WorkMail SMTP

📧 FUNCIONES GMAIL:
    - get_thread_gmail: Obtener threads de Gmail
    - send_email: Enviar email con Gmail
    - send_bulk_emails: Enviar múltiples emails con Gmail

🤖 FUNCIONES ELEVENLABS:
    - request_elevenLabs: Chat con agente ElevenLabs
    - demo_ventas: Chat con agente de ventas

⚠️ FUNCIONES OBSOLETAS (mantener por compatibilidad):
    - detectar_correos_aws: Usar detectar_correos_s3 en su lugar
    - obtener_historial_thread_aws: Usar obtener_historial_thread_s3 en su lugar
    - obtener_bodies_aws: Usar detectar_correos_s3 en su lugar

Formato de request:
{
    "function": "detectar_correos_s3",
    "params": {
        "max_results": 10
    }
}
"""

import json
import traceback
import logging
import ast

# Configurar logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# ==================================================
# 🔧 FUNCIONES DE GMAIL (abravopc@corporativosade.com.mx)
# ==================================================


def get_thread_gmail(params):
    """
    Función principal para obtener threads de Gmail
    Delega toda la lógica a gmail_resources
    """
    try:
        # Importar el módulo de recursos de Gmail
        import gmail_resources as resources

        # Delegar toda la ejecución al servicio
        result = resources.execute_get_thread(params)

        return result

    except Exception as e:
        logger.error(f"Error en get_thread_gmail: {str(e)}")
        logger.error(traceback.format_exc())
        raise Exception(f"Error ejecutando get_thread_gmail: {str(e)}")


def send_email(params):
    """
    Función para enviar un email con Gmail
    Delega toda la lógica a gmail_resources
    """
    try:
        # Importar el módulo de recursos de Gmail
        import gmail_resources as resources

        # Delegar toda la ejecución al servicio
        result = resources.execute_send_email(params)

        return result

    except Exception as e:
        logger.error(f"Error en send_email: {str(e)}")
        logger.error(traceback.format_exc())
        raise Exception(f"Error ejecutando send_email: {str(e)}")


def send_bulk_emails(params):
    """
    Función para enviar múltiples emails con Gmail
    Delega toda la lógica a gmail_resources
    """
    try:
        # Importar el módulo de recursos de Gmail
        import gmail_resources as resources

        # Delegar toda la ejecución al servicio
        result = resources.execute_send_bulk_emails(params)

        return result

    except Exception as e:
        logger.error(f"Error en send_bulk_emails: {str(e)}")
        logger.error(traceback.format_exc())
        raise Exception(f"Error ejecutando send_bulk_emails: {str(e)}")


# ==================================================
# 🔧 FUNCIONES DE ELEVEN LABS
# ==================================================


def request_elevenLabs(params):
    """
    Función principal para chat con ElevenLabs
    Delega toda la lógica a elevenlabs_resources
    """
    try:
        # Importar el módulo de recursos de ElevenLabs
        import elevenlabs_resources as resources

        # Delegar toda la ejecución al servicio
        result = resources.execute_request(params)

        return result

    except Exception as e:
        logger.error(f"Error en request_elevenLabs: {str(e)}")
        logger.error(traceback.format_exc())
        raise Exception(f"Error ejecutando request_elevenLabs: {str(e)}")


def demo_ventas(params):
    """
    Función para chat con el agente de VENTAS de ElevenLabs
    Agent ID: agent_5301kgj4kak4e9z9050phvz2d12t
    """
    try:
        # Importar el módulo de recursos de ElevenLabs
        import elevenlabs_resources as resources

        # Agregar agent_id de ventas a los parámetros
        params_ventas = params.copy()
        params_ventas["agent_id"] = "agent_5301kgj4kak4e9z9050phvz2d12t"

        # Delegar toda la ejecución al servicio
        result = resources.execute_request(params_ventas)

        return result

    except Exception as e:
        logger.error(f"Error en demo_ventas: {str(e)}")
        logger.error(traceback.format_exc())
        raise Exception(f"Error ejecutando demo_ventas: {str(e)}")


# ==================================================
# 🔧 FUNCIONES DE AWS PARA HILO
# ==================================================


def detectar_correos_aws(params):
    """
    ⚠️ FUNCIÓN OBSOLETA - Mantener solo para compatibilidad hacia atrás

    USAR EN SU LUGAR: detectar_correos_s3()

    Redirige automáticamente a detectar_correos_s3() que es la versión moderna.
    """
    try:
        logger.warning(
            "⚠️ detectar_correos_aws es obsoleta, redirigiendo a detectar_correos_s3"
        )

        # Redirigir a la versión S3 puro
        return detectar_correos_s3(params)

    except Exception as e:
        logger.error(f"Error en detectar_correos_aws: {str(e)}")
        logger.error(traceback.format_exc())
        raise Exception(f"Error ejecutando detectar_correos_aws: {str(e)}")


def obtener_bodies_aws(params):
    """
    ⚠️ FUNCIÓN OBSOLETA - Mantener solo para compatibilidad hacia atrás

    USAR EN SU LUGAR: detectar_correos_s3() que ya incluye los bodies
    """
    try:
        logger.warning(
            "⚠️ obtener_bodies_aws es obsoleta, usar detectar_correos_s3 en su lugar"
        )

        # Retornar estructura vacía compatible
        return {
            "correos": [],
            "total": 0,
            "message": "Función obsoleta - usar detectar_correos_s3",
        }

    except Exception as e:
        logger.error(f"Error en obtener_bodies_aws: {str(e)}")
        logger.error(traceback.format_exc())
        raise Exception(f"Error ejecutando obtener_bodies_aws: {str(e)}")


def obtener_historial_thread_aws(params):
    """
    ⚠️ FUNCIÓN OBSOLETA - Mantener solo para compatibilidad hacia atrás

    USAR EN SU LUGAR: obtener_historial_thread_s3()

    Redirige automáticamente a obtener_historial_thread_s3() que es la versión moderna.
    """
    try:
        logger.warning(
            "⚠️ obtener_historial_thread_aws es obsoleta, redirigiendo a obtener_historial_thread_s3"
        )

        # Redirigir a la versión S3 puro
        return obtener_historial_thread_s3(params)

    except Exception as e:
        logger.error(f"Error en obtener_historial_thread_aws: {str(e)}")
        logger.error(traceback.format_exc())
        raise Exception(f"Error ejecutando obtener_historial_thread_aws: {str(e)}")


def indexar_correos_historicos_s3(params):
    """
    🗂️ INDEXACIÓN MASIVA DE CORREOS HISTÓRICOS

    Esta función indexa TODOS los correos del INBOX y Sent Items en S3.
    ⚠️ EJECUTAR SOLO UNA VEZ para poblar el índice completo.

    Después de ejecutar esto, detectar_correos_s3() manejará incrementales.

    Parámetros:
        - max_messages (int): Máximo de mensajes a indexar (default: 500)

    Returns:
        - success (bool): True si se completó
        - nuevos_indexados (int): Cantidad de mensajes nuevos agregados
        - total_indice (int): Total de mensajes en el índice después
        - tiempo_segundos (float): Tiempo de ejecución

    Ejemplo:
        {
            "function": "indexar_correos_historicos_s3",
            "params": {
                "max_messages": 500
            }
        }
    """
    try:
        from aws_email_s3_pure import indexar_correos_historicos_s3

        # Obtener max_messages (default 500)
        max_messages = params.get("max_messages", 500)

        logger.info(f"🗂️ Iniciando indexación histórica (max: {max_messages})")

        # Ejecutar indexación
        result = indexar_correos_historicos_s3(max_messages=max_messages)

        logger.info(f"✅ Indexación completada: {result}")

        return result

    except Exception as e:
        logger.error(f"Error en indexar_correos_historicos_s3: {str(e)}")
        logger.error(traceback.format_exc())
        raise Exception(f"Error ejecutando indexar_correos_historicos_s3: {str(e)}")


def enviar_email_aws(params):
    """
    Función para enviar emails con AWS WorkMail SMTP
    Usa la versión S3 puro para compatibilidad
    """
    try:
        from aws_email_s3_pure import enviar_email_s3

        # Obtener parámetros requeridos
        destinatario = params.get("to") or params.get("destinatario")
        subject = params.get("subject") or params.get("asunto")
        body = params.get("body") or params.get("mensaje")

        # Validar parámetros requeridos
        if not destinatario:
            logger.warning("Falta el parámetro 'to' o 'destinatario'")
            return {
                "success": False,
                "message": "Falta el parámetro 'to' o 'destinatario'",
            }

        if not subject:
            logger.warning("Falta el parámetro 'subject' o 'asunto'")
            return {
                "success": False,
                "message": "Falta el parámetro 'subject' o 'asunto'",
            }

        if not body:
            logger.warning("Falta el parámetro 'body' o 'mensaje'")
            return {
                "success": False,
                "message": "Falta el parámetro 'body' o 'mensaje'",
            }

        # Obtener parámetros opcionales
        thread_id = params.get("thread_id")
        body_html = params.get("body_html")

        # 🔍 LOGGING DETALLADO: Ver thread_id tal cual llega desde Zapier
        if thread_id:
            logger.info(f"📧 HANDLER - Thread-ID recibido desde Zapier:")
            logger.info(f"   Valor RAW: '{thread_id}'")
            logger.info(f"   Longitud: {len(thread_id)} caracteres")
            logger.info(f"   Contiene '+': {'+' in thread_id}")
            logger.info(f"   Contiene '%': {'%' in thread_id}")
            logger.info(f"   Contiene espacio: {' ' in thread_id}")
            logger.info(f"   Repr: {repr(thread_id)}")

        # Ejecutar envío con versión S3
        result = enviar_email_s3(
            destinatario=destinatario,
            subject=subject,
            body=body,
            thread_id=thread_id,
            body_html=body_html,
        )

        return result

    except Exception as e:
        logger.error(f"Error en enviar_email_aws: {str(e)}")
        logger.error(traceback.format_exc())
        raise Exception(f"Error ejecutando enviar_email_aws: {str(e)}")


def detectar_correos_s3(params):
    """
    Detecta correos nuevos usando S3 como índice permanente
    NO usa cache - indexa automáticamente en S3

    Performance: ~0.10s (ya indexado) / ~3.23s (primera vez)
    """
    try:
        from aws_email_s3_pure import detectar_correos_s3 as detect_s3

        # La función S3 puro no acepta parámetros
        result = detect_s3()

        # Aplicar max_results si se especificó
        max_results = params.get("max_results")
        if max_results and isinstance(result, list):
            result = result[:max_results]

        num_emails = len(result) if isinstance(result, list) else 0
        logger.info(f"✅ detectar_correos_s3 completado: {num_emails} emails")
        return result

    except Exception as e:
        logger.error(f"Error en detectar_correos_s3: {str(e)}")
        logger.error(traceback.format_exc())
        raise Exception(f"Error ejecutando detectar_correos_s3: {str(e)}")


def obtener_historial_thread_s3(params):
    """
    Obtiene historial de thread usando S3 como base de datos permanente
    NO usa cache - lee directamente desde S3

    Performance: ~0.10s (ya indexado) / ~1.62s (primera vez)
    """
    try:
        from aws_email_s3_pure import obtener_historial_thread_s3 as get_hist_s3

        thread_id = params.get("thread_id")
        if not thread_id:
            raise ValueError("thread_id es requerido")

        message_id = params.get("message_id")

        result = get_hist_s3(thread_id=thread_id, message_id=message_id)

        # La función retorna una lista de mensajes
        num_mensajes = len(result) if isinstance(result, list) else 0
        logger.info(
            f"✅ obtener_historial_thread_s3 completado: {num_mensajes} mensajes"
        )
        return result

    except Exception as e:
        logger.error(f"Error en obtener_historial_thread_s3: {str(e)}")
        logger.error(traceback.format_exc())
        raise Exception(f"Error ejecutando obtener_historial_thread_s3: {str(e)}")


# ==================================================
# 🔧 FUNCIONES DE NUTRIBOT
# ==================================================


def menu_history(params):
    try:
        # Importar el módulo de recursos de Gmail
        import user_menu_History as resources

        # Delegar toda la ejecución al servicio
        result = resources.get_menu_users(params)

        return result

    except Exception as e:
        logger.error(f"Error en obtener historial: {str(e)}")
        logger.error(traceback.format_exc())
        raise Exception(f"Error ejecutando obtener historial: {str(e)}")


def get_nextday_menu(params):
    try:
        # Importar el módulo de recursos de Gmail
        import user_menu_History as resources

        # Delegar toda la ejecución al servicio
        result = resources.get_nextday_menu(params)

        return result

    except Exception as e:
        logger.error(f"Error en obtener historial: {str(e)}")
        logger.error(traceback.format_exc())
        raise Exception(f"Error ejecutando obtener historial: {str(e)}")


# ==================================================
# �🚀 HANDLER GENÉRICO
# ==================================================
def lambda_handler(event, context):
    """
    Handler principal de Lambda

    Acepta requests de:
        - API Gateway (body como string JSON)
        - Function URL (body como string JSON)
        - Invocación directa (body como dict)

    Args:
        event: Evento de Lambda (dict)
        context: Contexto de Lambda (objeto)

    Returns:
        Dict con statusCode y body (JSON string)
    """
    try:
        # ==================================================
        # 1. PARSEAR BODY
        # ==================================================
        # API Gateway envía body como string dentro de event.body
        # Invocación directa envía el payload directamente como event

        # Si tiene "body", viene de API Gateway
        if "body" in event:
            body = event.get("body")
            if isinstance(body, str):
                body = json.loads(body or "{}")
            else:
                body = body or {}
        else:
            # Invocación directa - el event ES el payload
            body = event

        logger.info(f"📥 Request recibido: {json.dumps(body, ensure_ascii=False)}")

        # ==================================================
        # 2. EXTRAER PARÁMETROS
        # ==================================================
        function_name = body.get("function")
        params = body.get("params", {})

        # Zapier/Make pueden enviar params como string JSON o Python dict string
        if isinstance(params, str):
            logger.info(f"🔍 Params original (string): {params}")
            try:
                # Intentar JSON primero (comillas dobles)
                params = json.loads(params)
                logger.info(f"✅ Parseado con JSON")
            except Exception as e1:
                logger.info(f"⚠️  JSON falló: {e1}")
                try:
                    # Si falla, intentar Python literal (comillas simples)
                    params = ast.literal_eval(params)
                    logger.info(f"✅ Parseado con ast.literal_eval")
                except Exception as e2:
                    logger.error(f"❌ Ambos parseos fallaron - JSON: {e1}, AST: {e2}")
                    params = {}

        # Log para debugging
        logger.info(f"🔧 Function: {function_name}")
        logger.info(f"🔧 Params type: {type(params)}")
        logger.info(f"🔧 Params: {params}")

        if not function_name:
            logger.warning("❌ Falta el parámetro 'function'")
            return {
                "statusCode": 400,
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps(
                    {
                        "error": "Falta el parámetro 'function'",
                        "available_functions": [
                            # ✅ PRINCIPALES (S3 PURO - RECOMENDADAS)
                            "detectar_correos_s3",
                            "obtener_historial_thread_s3",
                            "indexar_correos_historicos_s3",  # 🗂️ Indexación masiva
                            "enviar_email_aws",
                            # 🍽️ PUNTO DE VENTA
                            "menu_history",  # Historial de comidas por usuario
                            # 📧 GMAIL
                            "get_thread_gmail",
                            "send_email",
                            "send_bulk_emails",
                            # 🤖 ELEVENLABS
                            "request_elevenLabs",
                            "demo_ventas",
                            # ⚠️ OBSOLETAS (compatibilidad)
                            "detectar_correos_aws",
                            "obtener_historial_thread_aws",
                            "obtener_bodies_aws",
                        ],
                    },
                    ensure_ascii=False,
                ),
            }

        # ==================================================
        # 3. BUSCAR FUNCIÓN
        # ==================================================
        # Buscar la función por nombre en el scope global
        func = globals().get(function_name)
        if not callable(func):
            logger.warning(f"❌ Función '{function_name}' no encontrada")
            return {
                "statusCode": 404,
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps(
                    {
                        "error": f"Función '{function_name}' no encontrada",
                        "available_functions": [
                            # ✅ PRINCIPALES (S3 PURO - RECOMENDADAS)
                            "detectar_correos_s3",
                            "obtener_historial_thread_s3",
                            "indexar_correos_historicos_s3",  # 🗂️ Indexación masiva
                            "enviar_email_aws",
                            # 🍽️ PUNTO DE VENTA
                            "menu_history",  # Historial de comidas por usuario
                            # 📧 GMAIL
                            "get_thread_gmail",
                            "send_email",
                            "send_bulk_emails",
                            # 🤖 ELEVENLABS
                            "request_elevenLabs",
                            "demo_ventas",
                            # ⚠️ OBSOLETAS (compatibilidad)
                            "detectar_correos_aws",
                            "obtener_historial_thread_aws",
                            "obtener_bodies_aws",
                        ],
                    },
                    ensure_ascii=False,
                ),
            }

        # ==================================================
        # 4. EJECUTAR FUNCIÓN
        # ==================================================
        logger.info(f"🔄 Ejecutando función: {function_name}")
        result = func(params)

        logger.info(f"✅ Función ejecutada exitosamente")

        # ==================================================
        # 5. RETORNAR RESULTADO
        # ==================================================
        return {
            "statusCode": 200,
            "headers": {
                "Content-Type": "application/json",
                "Access-Control-Allow-Origin": "*",  # CORS
                "Access-Control-Allow-Methods": "POST, OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type",
            },
            "body": json.dumps(result, ensure_ascii=False),
        }

    except Exception as e:
        # ==================================================
        # 6. MANEJO DE ERRORES
        # ==================================================
        logger.error(f"❌ Error en lambda_handler: {str(e)}")
        logger.error(traceback.format_exc())

        return {
            "statusCode": 500,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps(
                {"error": str(e), "type": type(e).__name__}, ensure_ascii=False
            ),
        }
