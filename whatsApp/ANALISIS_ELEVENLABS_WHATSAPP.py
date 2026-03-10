"""
Análisis de la integración ElevenLabs + WhatsApp
=================================================

ANÁLISIS DEL ERROR: whatsapp_template_not_found
------------------------------------------------

El error indica que el template "hello_world" NO existe en tu cuenta
de WhatsApp Business de Meta vinculada a ElevenLabs.

¿POR QUÉ PASA ESTO?
-------------------

1. Los templates NO son universales - cada cuenta de WhatsApp Business
   tiene sus propios templates.

2. El template "hello_world" es un EJEMPLO de Meta que viene pre-creado
   en cuentas nuevas, pero:
   - Puede haber sido eliminado
   - Tu cuenta puede no tenerlo
   - El nombre exacto puede ser diferente

DATOS VERIFICADOS DE TU CONFIGURACIÓN:
--------------------------------------
- WhatsApp Phone Number ID: 951917657999457 ✓ (válido, formato correcto)
- Agent ID: agent_8401kbz5ha0hejdabdfj0wdy39qe ✓ (formato ElevenLabs correcto)
- API Key: ✓ (formato válido)
- Response 404 = API conectó correctamente pero template no encontrado

PASOS PARA RESOLVER:
--------------------

OPCIÓN 1: Ver templates existentes en Meta Business Manager

1. Ir a: https://business.facebook.com/
2. Navegar a: WhatsApp > Administrador de WhatsApp > Message Templates
3. Ver qué templates tienes APROBADOS
4. Copiar el nombre EXACTO del template que quieras usar

OPCIÓN 2: Crear un nuevo template

1. En WhatsApp Manager, crear nuevo template
2. Categoría recomendada: UTILITY (funciona sin opt-in explícito)
3. Nombre sugerido: "confirmacion_lead" o "bienvenida"
4. Contenido ejemplo: "Hola {{1}}, gracias por tu interés. ¿En qué podemos ayudarte?"
5. Esperar aprobación (puede tomar minutos a horas)

OPCIÓN 3: Ver templates via API de Meta

Necesitas tu ACCESS_TOKEN de Meta y el WABA_ID (WhatsApp Business Account ID).
El endpoint sería:
GET https://graph.facebook.com/v18.0/{WABA_ID}/message_templates

NOTA IMPORTANTE:
----------------
El "Phone Number ID" (951917657999457) NO es lo mismo que el WABA_ID.
- Phone Number ID: Identificador del número de teléfono específico
- WABA_ID: Identificador de la cuenta de WhatsApp Business completa

Para obtener templates necesitas el WABA_ID.

RESUMEN:
--------
✅ Conexión a ElevenLabs API: FUNCIONANDO
✅ Credenciales: VÁLIDAS
❌ Template "hello_world": NO EXISTE en tu cuenta

SIGUIENTE PASO:
---------------
1. Accede a Meta Business Manager
2. Ve a WhatsApp > Message Templates
3. Copia el nombre exacto de un template APROBADO
4. Actualiza el script con ese nombre

Si no tienes ningún template, debes crear uno y esperar aprobación.
"""

print(__doc__)
