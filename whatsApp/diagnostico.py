#!/usr/bin/env python
"""
Script de diagnóstico para verificar templates de WhatsApp y estado de mensajes.
"""

import os
import json
from dotenv import load_dotenv
from twilio.rest import Client
import time

load_dotenv()

ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")


def check_message_status(message_sid):
    """Verifica el estado de un mensaje específico"""
    client = Client(ACCOUNT_SID, AUTH_TOKEN)
    try:
        message = client.messages(message_sid).fetch()
        print(f"\n📋 Estado del mensaje {message_sid}:")
        print(f"   Status: {message.status}")
        print(f"   To: {message.to}")
        print(f"   From: {message.from_}")
        print(f"   Date Created: {message.date_created}")
        print(f"   Date Sent: {message.date_sent}")
        print(f"   Date Updated: {message.date_updated}")
        if message.error_code:
            print(f"   ❌ Error Code: {message.error_code}")
            print(f"   ❌ Error Message: {message.error_message}")
        return message
    except Exception as e:
        print(f"❌ Error al verificar mensaje: {str(e)}")
        return None


def list_templates():
    """Lista todos los templates de contenido disponibles"""
    client = Client(ACCOUNT_SID, AUTH_TOKEN)
    print("\n📝 Templates de contenido disponibles:")
    print("=" * 70)

    try:
        contents = client.content.v1.contents.list(limit=20)

        if not contents:
            print("⚠️  No se encontraron templates")
            return []

        for idx, content in enumerate(contents, 1):
            print(f"\n{idx}. {content.friendly_name}")
            print(f"   SID: {content.sid}")
            print(f"   Tipo: {content.types}")

            # Intentar obtener más detalles del template
            try:
                full_content = client.content.v1.contents(content.sid).fetch()
                if hasattr(full_content, "approval_requests"):
                    print(f"   Aprobación: {full_content.approval_requests}")
            except:
                pass

        return contents
    except Exception as e:
        print(f"❌ Error al listar templates: {str(e)}")
        return []


def check_whatsapp_sender():
    """Verifica el número de WhatsApp configurado"""
    from_number = os.getenv("TWILIO_WHATSAPP_FROM")
    print(f"\n📱 Número de WhatsApp origen configurado:")
    print(f"   {from_number}")
    return from_number


def check_recent_messages():
    """Lista los mensajes enviados recientemente"""
    client = Client(ACCOUNT_SID, AUTH_TOKEN)
    print("\n📨 Mensajes recientes (últimos 5):")
    print("=" * 70)

    try:
        messages = client.messages.list(limit=5)

        for msg in messages:
            print(f"\n   SID: {msg.sid}")
            print(f"   To: {msg.to}")
            print(f"   From: {msg.from_}")
            print(f"   Status: {msg.status}")
            print(f"   Created: {msg.date_created}")
            if msg.error_code:
                print(f"   ❌ Error: {msg.error_code} - {msg.error_message}")
    except Exception as e:
        print(f"❌ Error al listar mensajes: {str(e)}")


def main():
    print("=" * 70)
    print("🔍 DIAGNÓSTICO DE TWILIO WHATSAPP")
    print("=" * 70)

    if not ACCOUNT_SID or not AUTH_TOKEN:
        print("❌ Credenciales no configuradas")
        return

    # 1. Verificar número de WhatsApp
    check_whatsapp_sender()

    # 2. Listar templates disponibles
    templates = list_templates()

    # 3. Verificar mensajes recientes
    check_recent_messages()

    # 4. Verificar el último mensaje enviado (si existe)
    print("\n" + "=" * 70)
    print("💡 RECOMENDACIONES:")
    print("=" * 70)
    print(
        """
1. Verifica que el template esté APROBADO en Twilio Console:
   https://console.twilio.com/us1/develop/sms/content-template-builder
   
2. Asegúrate de que el número destino tenga WhatsApp instalado

3. El número destino debe haber aceptado recibir mensajes de tu negocio
   (opt-in requirement para WhatsApp Business)

4. Si usas un número de prueba (Sandbox), el destinatario debe unirse
   al sandbox primero enviando un mensaje con el código join

5. Verifica en Twilio Console > Monitor > Logs > Messaging
   para ver detalles del error del mensaje
    """
    )


if __name__ == "__main__":
    main()
