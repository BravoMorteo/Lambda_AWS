#!/usr/bin/env python
"""
Minimal script para enviar un template de WhatsApp usando Twilio.

Edita las constantes `TO_NUMBER` y `TEMPLATE_SID` en la parte superior para
probar con distintos números o templates.

Requisitos:
- Configurar las variables de entorno: TWILIO_ACCOUNT_SID y TWILIO_AUTH_TOKEN
- Opcional: TWILIO_WHATSAPP_FROM (si no se configura, debes editar FROM_NUMBER)

Uso:
  python send_template.py
"""

import os
import json
from dotenv import load_dotenv

load_dotenv()

from twilio.rest import Client

# ---- CONFIGURACIÓN (edita aquí) ----
# Número destino (hardcodeado). Cambia por el número que necesites.
TO_NUMBER = "+526442553137"  # ejemplo: +52 951297806 => +52951297806

# Template SID para `nuevo_registro_crm` (hardcodeado)
TEMPLATE_SID = "HXa834960a3b62d5098bd23f7de31c784d"

# Origen (usa la variable de entorno TWILIO_WHATSAPP_FROM si está configurada)
FROM_NUMBER = os.getenv("TWILIO_WHATSAPP_FROM", "whatsapp:+17866400795")

# Credenciales desde entorno
ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")


def main():
    if not ACCOUNT_SID or not AUTH_TOKEN:
        print(
            "❌ TWILIO_ACCOUNT_SID o TWILIO_AUTH_TOKEN no están configuradas en el entorno."
        )
        print(
            "   Configura las credenciales en tu archivo .env o en las variables de entorno."
        )
        return

    client = Client(ACCOUNT_SID, AUTH_TOKEN)

    to = TO_NUMBER
    if not to.startswith("whatsapp:"):
        to = f"whatsapp:{to}"

    from_ = FROM_NUMBER
    if not from_.startswith("whatsapp:"):
        from_ = f"whatsapp:{from_}"

    params = {
        "to": to,
        "content_sid": TEMPLATE_SID,
        "from_": from_,
    }

    try:
        msg = client.messages.create(**params)
        print("✅ Mensaje enviado (aceptado por Twilio):")
        print(f"   SID: {msg.sid}")
        print(f"   Status: {msg.status}")
        print(f"   To: {to}")
    except Exception as e:
        print("❌ Error al enviar mensaje:", str(e))


if __name__ == "__main__":
    main()
