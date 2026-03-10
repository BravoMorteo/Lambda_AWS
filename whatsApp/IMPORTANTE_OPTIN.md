# ⚠️ REQUISITO IMPORTANTE: OPT-IN DE WHATSAPP

## Error 63024: Invalid message recipient

Este error significa que el número destino **NO ha hecho opt-in** para recibir mensajes de tu WhatsApp Business.

## ¿Qué es el Opt-In?

WhatsApp Business Platform **REQUIERE** que los usuarios den su consentimiento explícito antes de recibir mensajes de tu negocio.

## Cómo hacer que un número haga Opt-In

### Opción 1: El usuario te envía un mensaje primero (MÁS FÁCIL)

1. El usuario abre WhatsApp
2. Agrega tu número de WhatsApp Business: **+17866400795**
3. **Envía cualquier mensaje** (ejemplo: "Hola", "Quiero información", etc.)
4. **Espera 30 segundos** para que Twilio registre el opt-in
5. **Ahora sí puedes enviarle mensajes** con tu script

### Opción 2: Formulario web con confirmación SMS

1. Implementas un formulario en tu sitio web
2. El usuario ingresa su número
3. Envías un SMS de confirmación
4. El usuario responde para confirmar

### Opción 3: WhatsApp Sandbox (solo para pruebas)

Para números de prueba, usa el [Twilio WhatsApp Sandbox](https://console.twilio.com/us1/develop/sms/try-it-out/whatsapp-learn):

1. Ve a Console > Messaging > Try it out > WhatsApp
2. Sigue las instrucciones para unir tu número al sandbox
3. Envía el código que te dan (ejemplo: "join example-word")

## Verificar si un número hizo opt-in

Puedes revisar en el diagnóstico si el mensaje llegó o si hubo error 63024:

```bash
python diagnostico.py
```

## ¿Por qué funcionó el mensaje a +5213333034359?

Ese número **SÍ hizo opt-in**, por eso el mensaje tiene estado "read" (leído). 
Los otros números (+526442553137 y +52951297806) **NO han hecho opt-in**, por eso aparecen como "undelivered" con error 63024.

## Solución Rápida

**Para probar tu script AHORA:**

1. Toma tu celular
2. Abre WhatsApp
3. Agrega el número **+17866400795**
4. Envíale **cualquier mensaje**
5. Espera 30 segundos
6. Cambia `TO_NUMBER` en `send_template.py` a tu número
7. Ejecuta: `python send_template.py`

## Referencias

- [WhatsApp Opt-In Requirements](https://developers.facebook.com/docs/whatsapp/guides/opt-in/)
- [Twilio WhatsApp Documentation](https://www.twilio.com/docs/whatsapp/api)
- [Error Codes](https://www.twilio.com/docs/api/errors/63024)
