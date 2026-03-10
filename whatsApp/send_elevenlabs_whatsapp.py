"""
Enviar mensaje de WhatsApp via ElevenLabs API
Esto permite que las respuestas vayan directamente al agente de ElevenLabs
"""

import requests

# ====== CONFIGURACIÓN ======
ELEVENLABS_API_KEY = "978fc7f3276f19f58ce70aefe11f32f77c72a69acd595ddeb6a26752ddeef9c8"
WHATSAPP_PHONE_NUMBER_ID = "951917657999457"
AGENT_ID = "agent_8401kbz5ha0hejdabdfj0wdy39qe"

# Número destino (sin el +52, solo el número)
TO_NUMBER = "522871322104"  # México código país + número

# Lista de templates comunes y códigos de idioma a probar
TEMPLATES_TO_TRY = [
    ("hello_world", "en_US"),
    ("hello_world", "en"),
    ("hello_world", "es"),
    ("hello_world", "es_MX"),
    ("sample_template", "en_US"),
    ("sample_purchase_feedback", "en_US"),
    ("sample_shipping_confirmation", "en_US"),
]


def send_whatsapp_template(template_name: str, language_code: str):
    """Enviar template de WhatsApp via ElevenLabs"""

    url = "https://api.elevenlabs.io/v1/convai/whatsapp/outbound-message"

    headers = {"xi-api-key": ELEVENLABS_API_KEY, "Content-Type": "application/json"}

    payload = {
        "whatsapp_phone_number_id": WHATSAPP_PHONE_NUMBER_ID,
        "whatsapp_user_id": TO_NUMBER,
        "template_name": template_name,
        "template_language_code": language_code,
        "template_params": [],  # hello_world no tiene parámetros
        "agent_id": AGENT_ID,
    }

    print("=" * 50)
    print("ENVIANDO MENSAJE VIA ELEVENLABS WHATSAPP API")
    print("=" * 50)
    print(f"Destino: {TO_NUMBER}")
    print(f"Template: {template_name}")
    print(f"Idioma: {language_code}")
    print(f"WhatsApp Phone ID: {WHATSAPP_PHONE_NUMBER_ID}")
    print(f"Agent ID: {AGENT_ID}")
    print("=" * 50)

    try:
        response = requests.post(url, json=payload, headers=headers)

        print(f"\nStatus Code: {response.status_code}")
        print(f"Response: {response.text}")

        if response.status_code == 200:
            data = response.json()
            print("\n✅ MENSAJE ENVIADO EXITOSAMENTE")
            print(f"Conversation ID: {data.get('conversation_id', 'N/A')}")
            return data
        else:
            print("\n❌ ERROR - Template no encontrado o inválido")
            return None

    except Exception as e:
        print(f"\n❌ EXCEPCIÓN: {str(e)}")
        return None


def try_all_templates():
    """Probar todos los templates de la lista"""
    print("\n" + "=" * 60)
    print("PROBANDO MÚLTIPLES TEMPLATES PARA ENCONTRAR UNO VÁLIDO")
    print("=" * 60 + "\n")

    for template_name, language_code in TEMPLATES_TO_TRY:
        print(f"\n>>> Probando: {template_name} ({language_code})")
        result = send_whatsapp_template(template_name, language_code)
        if result:
            print(
                f"\n🎉 ¡ÉXITO! Template encontrado: {template_name} ({language_code})"
            )
            return result
        print("-" * 40)

    print("\n" + "=" * 60)
    print("❌ NINGÚN TEMPLATE FUNCIONÓ")
    print("Necesitas crear un template en Meta WhatsApp Manager")
    print("o verificar qué templates tienes aprobados.")
    print("=" * 60)
    return None


if __name__ == "__main__":
    try_all_templates()
