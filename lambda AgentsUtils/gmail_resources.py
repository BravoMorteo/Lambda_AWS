"""
Gmail Resources - Lambda Adapter
=================================
Adaptador del servicio Gmail para AWS Lambda.

Maneja autenticación OAuth2 y obtención de threads.
"""

import os
import base64
import json
import logging
import time
from typing import Dict, List, Optional
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

logger = logging.getLogger()

# Scopes de Gmail
SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
]


class GmailService:
    """
    Cliente de Gmail API para Lambda
    """

    def __init__(self):
        """
        Inicializa el servicio de Gmail

        En Lambda, las credenciales vienen de:
        1. Variables de entorno (token serializado)
        2. AWS Secrets Manager (recomendado)
        """
        self.service = None
        self._load_credentials()

    def _load_credentials(self):
        """
        Carga credenciales desde variables de entorno

        Formato esperado en env var GMAIL_TOKEN:
        {
            "token": "ya29.xxx",
            "refresh_token": "1//xxx",
            "token_uri": "https://oauth2.googleapis.com/token",
            "client_id": "xxx.apps.googleusercontent.com",
            "client_secret": "xxx",
            "scopes": ["https://www.googleapis.com/auth/gmail.readonly"]
        }
        """
        try:
            # Opción 1: Token completo en variable de entorno
            token_json = os.environ.get("GMAIL_TOKEN")
            if token_json:
                token_data = json.loads(token_json)
                creds = Credentials.from_authorized_user_info(token_data, SCOPES)

                # Refrescar si es necesario
                if creds and creds.expired and creds.refresh_token:
                    logger.info("🔄 Refrescando token de Gmail...")
                    creds.refresh(Request())
                    logger.info("✅ Token refrescado")

                self.service = build("gmail", "v1", credentials=creds)
                logger.info("✅ Servicio Gmail inicializado")
                return

            # Opción 2: Credenciales individuales en env vars
            refresh_token = os.environ.get("GMAIL_REFRESH_TOKEN")
            client_id = os.environ.get("GMAIL_CLIENT_ID")
            client_secret = os.environ.get("GMAIL_CLIENT_SECRET")

            if refresh_token and client_id and client_secret:
                token_data = {
                    "refresh_token": refresh_token,
                    "token_uri": "https://oauth2.googleapis.com/token",
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "scopes": SCOPES,
                }
                creds = Credentials.from_authorized_user_info(token_data, SCOPES)
                creds.refresh(Request())

                self.service = build("gmail", "v1", credentials=creds)
                logger.info("✅ Servicio Gmail inicializado (refresh_token)")
                return

            raise ValueError(
                "❌ No se encontraron credenciales de Gmail. "
                "Configura GMAIL_TOKEN o GMAIL_REFRESH_TOKEN + GMAIL_CLIENT_ID + GMAIL_CLIENT_SECRET"
            )

        except Exception as e:
            logger.error(f"❌ Error cargando credenciales Gmail: {str(e)}")
            raise

    def get_thread(self, thread_id: str) -> dict:
        """
        Obtiene un thread completo de Gmail

        Args:
            thread_id: ID del thread a obtener

        Returns:
            Dict con información del thread y mensajes
        """
        try:
            if not self.service:
                raise Exception("Servicio Gmail no inicializado")

            logger.info(f"📧 Obteniendo thread: {thread_id}")

            # Obtener thread completo
            thread = (
                self.service.users()
                .threads()
                .get(userId="me", id=thread_id, format="full")
                .execute()
            )

            messages = thread.get("messages", [])
            logger.info(f"📬 Thread con {len(messages)} mensajes")

            # Parsear mensajes
            parsed_messages = []
            for msg in messages:
                parsed_msg = self._parse_message(msg)
                parsed_messages.append(parsed_msg)

            # Construir resultado
            result = {
                "status": "success",
                "thread_id": thread_id,
                "message_count": len(parsed_messages),
                "messages": parsed_messages,
                "snippet": thread.get("snippet", ""),
            }

            return result

        except HttpError as e:
            logger.error(f"❌ Error HTTP Gmail: {e}")
            return {
                "status": "error",
                "error": f"Error HTTP: {e.status_code}",
                "detail": str(e),
            }
        except Exception as e:
            logger.error(f"❌ Error obteniendo thread: {str(e)}")
            return {"status": "error", "error": str(e)}

    def _parse_message(self, message: dict) -> dict:
        """
        Parsea un mensaje de Gmail
        """
        msg_id = message.get("id", "")
        headers = message.get("payload", {}).get("headers", [])

        # Extraer headers importantes
        subject = ""
        from_email = ""
        to_email = ""
        date = ""

        for header in headers:
            name = header.get("name", "").lower()
            value = header.get("value", "")

            if name == "subject":
                subject = value
            elif name == "from":
                from_email = value
            elif name == "to":
                to_email = value
            elif name == "date":
                date = value

        # Extraer body
        body = self._get_message_body(message.get("payload", {}))

        return {
            "id": msg_id,
            "subject": subject,
            "from": from_email,
            "to": to_email,
            "date": date,
            "body": body,
            "snippet": message.get("snippet", ""),
        }

    def _get_message_body(self, payload: dict) -> str:
        """
        Extrae el body de un mensaje (maneja multipart)
        """
        body = ""

        # Si tiene body directo
        if "body" in payload and "data" in payload["body"]:
            body_data = payload["body"]["data"]
            body = base64.urlsafe_b64decode(body_data).decode("utf-8", errors="ignore")
            return body

        # Si es multipart
        if "parts" in payload:
            for part in payload["parts"]:
                mime_type = part.get("mimeType", "")

                # Buscar parte text/plain o text/html
                if mime_type == "text/plain":
                    if "data" in part.get("body", {}):
                        body_data = part["body"]["data"]
                        body = base64.urlsafe_b64decode(body_data).decode(
                            "utf-8", errors="ignore"
                        )
                        break
                elif mime_type == "text/html" and not body:
                    if "data" in part.get("body", {}):
                        body_data = part["body"]["data"]
                        body = base64.urlsafe_b64decode(body_data).decode(
                            "utf-8", errors="ignore"
                        )

                # Recursivo para multipart anidado
                if "parts" in part:
                    nested_body = self._get_message_body(part)
                    if nested_body and not body:
                        body = nested_body

        return body

    def generate_conversational_text(self, messages: List[dict]) -> str:
        """
        Genera texto conversacional desde mensajes
        """
        lines = []
        lines.append("=== CONVERSACIÓN DE EMAIL ===\n")

        for i, msg in enumerate(messages, 1):
            lines.append(f"--- Mensaje {i} ---")
            lines.append(f"De: {msg.get('from', 'Desconocido')}")
            lines.append(f"Para: {msg.get('to', 'Desconocido')}")
            lines.append(f"Asunto: {msg.get('subject', 'Sin asunto')}")
            lines.append(f"Fecha: {msg.get('date', 'Desconocida')}")
            lines.append(f"\n{msg.get('body', '(sin contenido)')}\n")

        return "\n".join(lines)

    def send_email(
        self,
        to: str,
        subject: str,
        body: str,
        cc: Optional[str] = None,
        bcc: Optional[str] = None,
        html: bool = False,
    ) -> dict:
        """
        Envía un email usando Gmail API

        Args:
            to: Destinatario(s), separados por coma
            subject: Asunto del email
            body: Cuerpo del mensaje
            cc: Copia (opcional)
            bcc: Copia oculta (opcional)
            html: Si True, el body se envía como HTML

        Returns:
            Dict con status y message_id
        """
        try:
            if not self.service:
                raise Exception("Servicio Gmail no inicializado")

            logger.info(f"📧 Enviando email a: {to}")

            # Crear mensaje
            if html:
                message = MIMEMultipart("alternative")
                message.attach(MIMEText(body, "html"))
            else:
                message = MIMEText(body, "plain", "utf-8")

            message["To"] = to
            message["Subject"] = subject

            if cc:
                message["Cc"] = cc
            if bcc:
                message["Bcc"] = bcc

            # Codificar en base64
            raw_message = base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8")

            # Enviar
            send_result = (
                self.service.users()
                .messages()
                .send(userId="me", body={"raw": raw_message})
                .execute()
            )

            message_id = send_result.get("id", "")
            logger.info(f"✅ Email enviado - ID: {message_id}")

            return {
                "status": "success",
                "message_id": message_id,
                "to": to,
                "subject": subject,
            }

        except HttpError as e:
            logger.error(f"❌ Error HTTP Gmail: {e}")
            return {
                "status": "error",
                "error": f"Error HTTP: {e.status_code}",
                "detail": str(e),
            }
        except Exception as e:
            logger.error(f"❌ Error enviando email: {str(e)}")
            return {"status": "error", "error": str(e)}

    def send_bulk_emails(self, emails: List[Dict], delay_seconds: float = 1.0) -> dict:
        """
        Envía múltiples emails con delay entre cada uno

        Args:
            emails: Lista de dicts con {to, subject, body, cc?, bcc?, html?}
            delay_seconds: Delay entre emails (para evitar rate limits)

        Returns:
            Dict con resultados de cada envío
        """
        try:
            logger.info(f"📧 Enviando {len(emails)} emails...")

            results = []
            successful = 0
            failed = 0

            for i, email_data in enumerate(emails, 1):
                try:
                    # Extraer parámetros
                    to = email_data.get("to")
                    subject = email_data.get("subject")
                    body = email_data.get("body")
                    cc = email_data.get("cc")
                    bcc = email_data.get("bcc")
                    html = email_data.get("html", False)

                    # Validar campos requeridos
                    if not to or not subject or not body:
                        results.append(
                            {
                                "index": i,
                                "status": "error",
                                "error": "Faltan campos requeridos (to, subject, body)",
                            }
                        )
                        failed += 1
                        continue

                    # Enviar email
                    result = self.send_email(to, subject, body, cc, bcc, html)
                    result["index"] = i

                    if result.get("status") == "success":
                        successful += 1
                    else:
                        failed += 1

                    results.append(result)

                    # Delay entre envíos (excepto el último)
                    if i < len(emails):
                        time.sleep(delay_seconds)

                except Exception as e:
                    logger.error(f"❌ Error en email {i}: {str(e)}")
                    results.append({"index": i, "status": "error", "error": str(e)})
                    failed += 1

            logger.info(
                f"✅ Envío masivo completado: {successful} exitosos, {failed} fallidos"
            )

            return {
                "status": "success",
                "total": len(emails),
                "successful": successful,
                "failed": failed,
                "results": results,
            }

        except Exception as e:
            logger.error(f"❌ Error en envío masivo: {str(e)}")
            return {"status": "error", "error": str(e)}


def execute_get_thread(params: dict) -> dict:
    """
    Ejecuta obtención de thread de Gmail (función síncrona para Lambda)

    Args:
        params: Dict con thread_id

    Returns:
        Dict con status, messages, etc.
    """
    try:
        # Extraer parámetros
        thread_id = params.get("thread_id")
        if not thread_id:
            return {"status": "error", "error": "Parámetro 'thread_id' es requerido"}

        # Convertir thread_id a string si viene como número
        thread_id = str(thread_id)

        # Crear servicio
        service = GmailService()

        # Obtener thread
        result = service.get_thread(thread_id)

        # Si se solicita texto conversacional
        if (
            params.get("format") == "conversational"
            and result.get("status") == "success"
        ):
            messages = result.get("messages", [])
            conversational_text = service.generate_conversational_text(messages)
            result["conversational_text"] = conversational_text

        return result

    except Exception as e:
        logger.error(f"Error en execute_get_thread: {str(e)}")
        return {
            "status": "error",
            "error": str(e),
            "thread_id": params.get("thread_id", ""),
        }


def execute_send_email(params: dict) -> dict:
    """
    Ejecuta envío de email (función síncrona para Lambda)

    Args:
        params: Dict con to, subject, body, cc?, bcc?, html?

    Returns:
        Dict con status y message_id
    """
    try:
        # Validar parámetros requeridos
        to = params.get("to")
        subject = params.get("subject")
        body = params.get("body")

        if not to:
            return {"status": "error", "error": "Parámetro 'to' es requerido"}
        if not subject:
            return {"status": "error", "error": "Parámetro 'subject' es requerido"}
        if not body:
            return {"status": "error", "error": "Parámetro 'body' es requerido"}

        # Parámetros opcionales
        cc = params.get("cc")
        bcc = params.get("bcc")
        html = params.get("html", False)

        # Crear servicio
        service = GmailService()

        # Enviar email
        result = service.send_email(to, subject, body, cc, bcc, html)

        return result

    except Exception as e:
        logger.error(f"Error en execute_send_email: {str(e)}")
        return {
            "status": "error",
            "error": str(e),
        }


def execute_send_bulk_emails(params: dict) -> dict:
    """
    Ejecuta envío masivo de emails (función síncrona para Lambda)

    Args:
        params: Dict con {
            emails: [
                {to, subject, body, cc?, bcc?, html?},
                ...
            ],
            delay_seconds?: 1.0
        }

    Returns:
        Dict con resultados de cada envío
    """
    try:
        # Validar parámetros
        emails = params.get("emails")
        if not emails:
            return {"status": "error", "error": "Parámetro 'emails' es requerido"}

        if not isinstance(emails, list):
            return {"status": "error", "error": "Parámetro 'emails' debe ser un array"}

        if len(emails) == 0:
            return {"status": "error", "error": "El array 'emails' está vacío"}

        # Parámetros opcionales
        delay_seconds = params.get("delay_seconds", 1.0)

        # Crear servicio
        service = GmailService()

        # Enviar emails
        result = service.send_bulk_emails(emails, delay_seconds)

        return result

    except Exception as e:
        logger.error(f"Error en execute_send_bulk_emails: {str(e)}")
        return {
            "status": "error",
            "error": str(e),
        }
