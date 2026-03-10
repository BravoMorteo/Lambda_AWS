"""
Script para enviar templates de WhatsApp usando Meta Cloud API directamente
(sin usar Twilio como intermediario)

IMPORTANTE:
- El opt-in sigue siendo OBLIGATORIO con Meta directo
- Este script es para usar tu propio número registrado con Meta
- Debes tener una cuenta de desarrollador de Meta configurada

Requisitos:
1. Cuenta de desarrollador en Meta (developers.facebook.com)
2. Meta App creada con WhatsApp Business use case
3. Número de teléfono registrado y verificado con Meta
4. Templates aprobados por Meta
5. System User Token con permisos whatsapp_business_messaging
"""

import requests
import json
from typing import List, Optional, Dict, Any
from datetime import datetime

# =====================================================
# CONFIGURACIÓN - OBTENER DE META DEVELOPER CONSOLE
# =====================================================

# Token de acceso del System User (permanente)
# Obtener en: Business Settings → System Users → Generate Token
WHATSAPP_TOKEN = "tu_token_de_sistema_user_aqui"  # Cambiar por tu token real

# Phone Number ID (NO es tu número de teléfono, es el ID de Meta)
# Obtener en: Meta App → WhatsApp → API Setup
PHONE_NUMBER_ID = "tu_phone_number_id_aqui"  # Ej: "123456789012345"

# Versión de la API de WhatsApp
WHATSAPP_VERSION = "v23.0"

# URL base de Graph API
BASE_URL = f"https://graph.facebook.com/{WHATSAPP_VERSION}"


# =====================================================
# FUNCIONES PRINCIPALES
# =====================================================


def send_template(
    to_number: str,
    template_name: str,
    language_code: str = "es_MX",
    body_parameters: Optional[List[str]] = None,
    header_parameters: Optional[List[Dict[str, str]]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Envía un mensaje de template usando Meta Cloud API

    Args:
        to_number: Número destino SIN el símbolo + (ej: "526442553137")
        template_name: Nombre del template aprobado en Meta
        language_code: Código de idioma del template (ej: "es_MX", "en_US")
        body_parameters: Lista de valores para variables en el cuerpo del template
        header_parameters: Parámetros para el header (si el template tiene header con variables)

    Returns:
        Respuesta de la API si exitoso, None si falla

    IMPORTANTE: El número destino DEBE haber dado opt-in previamente
    """

    url = f"{BASE_URL}/{PHONE_NUMBER_ID}/messages"

    headers = {
        "Authorization": f"Bearer {WHATSAPP_TOKEN}",
        "Content-Type": "application/json",
    }

    # Construcción de componentes del template
    components = []

    # Header (si tiene parámetros)
    if header_parameters:
        components.append({"type": "header", "parameters": header_parameters})

    # Body (parámetros del cuerpo del mensaje)
    if body_parameters:
        components.append(
            {
                "type": "body",
                "parameters": [
                    {"type": "text", "text": str(param)} for param in body_parameters
                ],
            }
        )

    # Payload completo
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to_number,
        "type": "template",
        "template": {"name": template_name, "language": {"code": language_code}},
    }

    # Agregar componentes si existen
    if components:
        payload["template"]["components"] = components

    print(f"\n📤 Enviando template '{template_name}' a {to_number}...")
    print(f"📋 Payload: {json.dumps(payload, indent=2, ensure_ascii=False)}")

    try:
        response = requests.post(url, json=payload, headers=headers, timeout=10)

        if response.status_code == 200:
            result = response.json()
            message_id = result.get("messages", [{}])[0].get("id", "N/A")
            print(f"✅ Mensaje enviado exitosamente")
            print(f"📨 Message ID: {message_id}")
            print(f"🕐 Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            return result
        else:
            print(f"❌ Error al enviar mensaje")
            print(f"📊 Status Code: {response.status_code}")
            print(f"📄 Respuesta: {response.text}")

            # Analizar errores comunes
            try:
                error_data = response.json()
                error_message = error_data.get("error", {}).get(
                    "message", "Unknown error"
                )
                error_code = error_data.get("error", {}).get("code", "N/A")

                print(f"\n⚠️  Detalles del error:")
                print(f"   Código: {error_code}")
                print(f"   Mensaje: {error_message}")

                # Errores comunes y soluciones
                if (
                    "opt-in" in error_message.lower()
                    or "recipient" in error_message.lower()
                ):
                    print(f"\n❗ ERROR DE OPT-IN:")
                    print(
                        f"   El número {to_number} NO ha dado consentimiento para recibir mensajes"
                    )
                    print(
                        f"   Solución: Implementar mecanismo de opt-in (Click-to-Chat, QR, etc.)"
                    )
                elif "template" in error_message.lower():
                    print(f"\n❗ ERROR DE TEMPLATE:")
                    print(
                        f"   El template '{template_name}' puede no existir o no estar aprobado"
                    )
                    print(f"   Solución: Verificar templates en Meta Business Manager")
                elif "parameter" in error_message.lower():
                    print(f"\n❗ ERROR DE PARÁMETROS:")
                    print(f"   Los parámetros enviados no coinciden con el template")
                    print(f"   Solución: Verificar cantidad y tipo de parámetros")

            except json.JSONDecodeError:
                pass

            return None

    except requests.exceptions.Timeout:
        print(f"❌ Timeout: La solicitud tardó demasiado")
        return None
    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {e}")
        return None


def send_text_message(to_number: str, message: str) -> Optional[Dict[str, Any]]:
    """
    Envía un mensaje de texto libre (solo funciona dentro de la ventana de 24h)

    Args:
        to_number: Número destino SIN el símbolo + (ej: "526442553137")
        message: Texto del mensaje

    Returns:
        Respuesta de la API si exitoso, None si falla

    IMPORTANTE: Solo funciona si el usuario te ha enviado un mensaje en las últimas 24 horas
    """

    url = f"{BASE_URL}/{PHONE_NUMBER_ID}/messages"

    headers = {
        "Authorization": f"Bearer {WHATSAPP_TOKEN}",
        "Content-Type": "application/json",
    }

    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to_number,
        "type": "text",
        "text": {"preview_url": False, "body": message},
    }

    print(f"\n📤 Enviando mensaje de texto a {to_number}...")

    try:
        response = requests.post(url, json=payload, headers=headers, timeout=10)

        if response.status_code == 200:
            result = response.json()
            message_id = result.get("messages", [{}])[0].get("id", "N/A")
            print(f"✅ Mensaje enviado exitosamente")
            print(f"📨 Message ID: {message_id}")
            return result
        else:
            print(f"❌ Error al enviar mensaje")
            print(f"📊 Status Code: {response.status_code}")
            print(f"📄 Respuesta: {response.text}")

            if (
                "24 hour" in response.text
                or "customer service window" in response.text.lower()
            ):
                print(f"\n⚠️  ERROR DE VENTANA DE 24 HORAS:")
                print(
                    f"   No puedes enviar mensajes de texto libre fuera de la ventana de 24h"
                )
                print(
                    f"   Solución: Usa templates aprobados para mensajes iniciados por el negocio"
                )

            return None

    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {e}")
        return None


def get_message_status(message_id: str) -> Optional[Dict[str, Any]]:
    """
    Obtiene el estado de un mensaje enviado

    Args:
        message_id: ID del mensaje (obtenido al enviar)

    Returns:
        Información del estado del mensaje
    """

    url = f"{BASE_URL}/{message_id}"

    headers = {"Authorization": f"Bearer {WHATSAPP_TOKEN}"}

    try:
        response = requests.get(url, headers=headers, timeout=10)

        if response.status_code == 200:
            return response.json()
        else:
            print(f"❌ Error al obtener estado: {response.status_code}")
            return None

    except requests.exceptions.RequestException as e:
        print(f"❌ Error de conexión: {e}")
        return None


# =====================================================
# EJEMPLO DE USO
# =====================================================

if __name__ == "__main__":
    print("=" * 70)
    print("  WhatsApp Business - Meta Cloud API (Directo)")
    print("=" * 70)

    # ⚠️ IMPORTANTE: Antes de ejecutar, configura las variables arriba:
    # - WHATSAPP_TOKEN
    # - PHONE_NUMBER_ID

    if WHATSAPP_TOKEN == "tu_token_de_sistema_user_aqui":
        print("\n❌ ERROR DE CONFIGURACIÓN")
        print("   Debes configurar WHATSAPP_TOKEN y PHONE_NUMBER_ID")
        print("   Edita este archivo y cambia las variables al inicio")
        print("\nPasos para obtener credenciales:")
        print("1. Ir a https://developers.facebook.com/apps")
        print("2. Seleccionar tu app o crear una nueva")
        print("3. Agregar WhatsApp Business use case")
        print("4. En API Setup, obtener Phone Number ID")
        print("5. En Business Settings → System Users → Generate Token")
        print("   Permisos: whatsapp_business_messaging, whatsapp_business_management")
        exit(1)

    # Ejemplo 1: Enviar template "nuevo_registro_crm"
    # IMPORTANTE: Debes haber creado este template en Meta Business Manager
    # y debe estar aprobado antes de usarlo

    print("\n📝 Ejemplo 1: Enviar template con parámetros")
    print("-" * 70)

    resultado = send_template(
        to_number="526442553137",  # ⚠️ Este número DEBE haber dado opt-in
        template_name="nuevo_registro_crm",
        language_code="es_MX",
        body_parameters=[
            "Juan Pérez",  # {{1}} - nombre
            "juan.perez@email.com",  # {{2}} - email
            "6442553137",  # {{3}} - telefono
            "Producto Premium",  # {{4}} - producto
            "2025-01-15",  # {{5}} - fecha_registro
            "Ciudad de México",  # {{6}} - ciudad
        ],
    )

    # Ejemplo 2: Template simple sin parámetros (ej: hello_world)
    print("\n\n📝 Ejemplo 2: Template simple sin parámetros")
    print("-" * 70)

    resultado2 = send_template(
        to_number="526442553137", template_name="hello_world", language_code="en_US"
    )

    # Ejemplo 3: Mensaje de texto libre (solo funciona en ventana de 24h)
    print("\n\n📝 Ejemplo 3: Mensaje de texto libre (requiere ventana de 24h)")
    print("-" * 70)

    resultado3 = send_text_message(
        to_number="526442553137",
        message="¡Gracias por tu mensaje! ¿En qué puedo ayudarte?",
    )

    print("\n" + "=" * 70)
    print("  Proceso completado")
    print("=" * 70)
    print("\n⚠️  RECORDATORIO IMPORTANTE:")
    print("   - El opt-in es OBLIGATORIO con Meta Cloud API")
    print("   - Usa optin_manager.py para gestionar consentimientos")
    print("   - Revisa COMPARACION_TWILIO_VS_META.md para más info")
    print("=" * 70 + "\n")
