"""
ElevenLabs Resources - Lambda Adapter
======================================
Adaptador del servicio ElevenLabs para AWS Lambda.

Convierte el servicio async de ElevenLabs en función síncrona
ejecutable en Lambda.
"""

import os
import asyncio
import json
import uuid
import logging
from typing import Optional
import aiohttp
import websockets

logger = logging.getLogger()


class ElevenLabsService:
    """
    Cliente de ElevenLabs ConvAI para Lambda
    """

    def __init__(self):
        """
        Inicializa el servicio con variables de entorno
        """
        self.api_key = os.environ.get("ELEVEN_API_KEY", "")
        self.agent_id = os.environ.get("ELEVENLABS_AGENT_ID", "")
        self.ws_url = "wss://api.elevenlabs.io/v1/convai/conversation"
        self.api_url = "https://api.elevenlabs.io/v1"

        if not self.api_key:
            raise ValueError("❌ Variable ELEVEN_API_KEY no configurada")
        if not self.agent_id:
            raise ValueError("❌ Variable ELEVENLABS_AGENT_ID no configurada")

    async def get_signed_url(self, agent_id: Optional[str] = None) -> str:
        """
        Obtiene un signed URL para conectar vía WebSocket
        """
        agent = agent_id or self.agent_id
        url = f"{self.api_url}/convai/conversation/get_signed_url?agent_id={agent}"
        headers = {"xi-api-key": self.api_key}

        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=headers) as response:
                if response.status != 200:
                    text = await response.text()
                    raise Exception(
                        f"Error al obtener signed URL: {response.status} - {text}"
                    )
                data = await response.json()
                signed_url = data.get("signed_url")
                if not signed_url:
                    raise Exception("signed_url no presente en la respuesta")
                return signed_url

    async def chat(
        self,
        message: str,
        agent_id: Optional[str] = None,
        session_id: Optional[str] = None,
        max_retries: int = 3,
        timeout: int = 60,
    ) -> dict:
        """
        Envía un mensaje al agente y obtiene la respuesta con RETRY AUTOMÁTICO
        """
        original_session = session_id or str(uuid.uuid4())
        agent = agent_id or self.agent_id

        for attempt in range(max_retries):
            try:
                if attempt == 0:
                    session = original_session
                    logger.info(
                        f"🔄 Intento {attempt + 1}/{max_retries} - "
                        f"Session original: {session[:8]}..."
                    )
                else:
                    session = str(uuid.uuid4())
                    logger.info(
                        f"🔄 Intento {attempt + 1}/{max_retries} - "
                        f"🆕 NUEVA conversación: {session[:8]}..."
                    )

                logger.info(f"📝 Mensaje: '{message[:50]}...'")

                result = await self._chat_attempt(
                    message=message, agent=agent, session=session, timeout=timeout
                )

                if result["status"] == "success":
                    logger.info(f"✅ Respuesta exitosa en intento {attempt + 1}")
                    return result

                error = result.get("error", "")
                if "timeout" not in error.lower() and "timed out" not in error.lower():
                    logger.warning(f"❌ Error no recuperable (no es timeout): {error}")
                    return result

                if attempt < max_retries - 1:
                    wait_time = 2**attempt
                    logger.warning(
                        f"⚠️ Timeout en intento {attempt + 1}/{max_retries}. "
                        f"Reintentando en {wait_time}s..."
                    )
                    await asyncio.sleep(wait_time)
                    continue
                else:
                    logger.error(f"❌ FALLÓ después de {max_retries} intentos.")
                    return result

            except Exception as e:
                logger.error(f"❌ Excepción en intento {attempt + 1}: {e}")

                if attempt < max_retries - 1:
                    wait_time = 2**attempt
                    logger.info(f"🔄 Reintentando en {wait_time}s...")
                    await asyncio.sleep(wait_time)
                    continue
                else:
                    return {
                        "session_id": session,
                        "agent_response": "",
                        "audio_base64": None,
                        "conversation_id": None,
                        "status": "error",
                        "error": f"Falló después de {max_retries} intentos: {str(e)}",
                    }

        return {
            "session_id": session,
            "agent_response": "",
            "audio_base64": None,
            "conversation_id": None,
            "status": "error",
            "error": "Error desconocido en retry logic",
        }

    async def _chat_attempt(
        self,
        message: str,
        agent: str,
        session: str,
        timeout: int = 60,
    ) -> dict:
        """
        Intento individual de chat
        """
        response_data = {
            "session_id": session,
            "agent_response": "",
            "audio_base64": None,
            "conversation_id": None,
            "status": "pending",
        }

        text_chunks = []
        audio_chunks = []

        try:
            signed_url = await self.get_signed_url(agent)
            logger.debug(f"🔑 Signed URL obtenido")

            try:
                async with asyncio.timeout(timeout):
                    async with websockets.connect(signed_url) as ws:
                        logger.debug(f"🔌 WebSocket conectado")

                        # Recibir metadatos iniciales
                        try:
                            init_msg = await asyncio.wait_for(ws.recv(), timeout=5.0)
                            init_data = json.loads(init_msg)

                            if (
                                init_data.get("type")
                                == "conversation_initiation_metadata"
                            ):
                                response_data["conversation_id"] = init_data.get(
                                    "conversation_initiation_metadata_event", {}
                                ).get("conversation_id")
                                logger.debug(
                                    f"🆔 Conversation ID: "
                                    f"{response_data['conversation_id'][:12]}..."
                                )
                        except asyncio.TimeoutError:
                            logger.debug("⏭️ No se recibieron metadatos iniciales")
                            pass

                        # Enviar mensaje del usuario
                        user_message = {"type": "user_message", "text": message}
                        await ws.send(json.dumps(user_message))
                        logger.debug(f"📤 Mensaje enviado")

                        await asyncio.sleep(1.0)

                        # Recibir respuestas
                        timeout_counter = 0
                        max_wait = 30
                        response_received = False

                        while timeout_counter < max_wait:
                            try:
                                msg = await asyncio.wait_for(ws.recv(), timeout=1.0)
                                data = json.loads(msg)
                                msg_type = data.get("type")

                                if msg_type == "agent_response":
                                    text = (
                                        data.get("agent_response_event", {}).get(
                                            "agent_response"
                                        )
                                        or data.get("text")
                                        or data.get("response")
                                        or data.get("content", "")
                                    )
                                    if text:
                                        text_chunks.append(text)
                                        response_received = True
                                        logger.debug(f"📨 Respuesta: {text[:50]}...")
                                        break

                                elif msg_type == "audio":
                                    audio_data = data.get("audio_event", {}).get(
                                        "audio_base_64"
                                    )
                                    if audio_data:
                                        audio_chunks.append(audio_data)

                                elif msg_type == "interruption":
                                    logger.debug("🛑 Interrupción detectada")
                                    break

                                elif msg_type == "ping":
                                    pong = {
                                        "type": "pong",
                                        "event_id": data.get("ping_event", {}).get(
                                            "event_id"
                                        ),
                                    }
                                    await ws.send(json.dumps(pong))
                                    logger.debug("🏓 Pong enviado")

                                timeout_counter = 0

                            except asyncio.TimeoutError:
                                timeout_counter += 1
                                if response_received:
                                    logger.debug(
                                        f"⏰ Timeout después de respuesta ({timeout_counter}s)"
                                    )
                                    break
                                continue

                        # Construir respuesta final
                        if text_chunks:
                            response_data["agent_response"] = "".join(text_chunks)
                            response_data["status"] = "success"
                            if audio_chunks:
                                response_data["audio_base64"] = "".join(audio_chunks)
                        else:
                            response_data["status"] = "error"
                            response_data["error"] = (
                                "No se recibió respuesta del agente"
                            )

                        return response_data

            except asyncio.TimeoutError:
                logger.warning(f"⏰ Timeout global ({timeout}s)")
                if text_chunks:
                    response_data["agent_response"] = "".join(text_chunks)
                    response_data["status"] = "success"
                    return response_data
                else:
                    response_data["status"] = "error"
                    response_data["error"] = (
                        f"Timeout después de {timeout}s sin respuesta"
                    )
                    return response_data

        except Exception as e:
            logger.error(f"❌ Error en _chat_attempt: {e}")
            response_data["status"] = "error"
            response_data["error"] = str(e)
            return response_data


def execute_request(params: dict) -> dict:
    """
    Ejecuta request a ElevenLabs (función síncrona para Lambda)

    Args:
        params: Dict con message, session_id (opcional), agent_id (opcional)

    Returns:
        Dict con status, agent_response, session_id, conversation_id
    """
    try:
        # Extraer parámetros
        message = params.get("message")
        if not message:
            return {"status": "error", "error": "Parámetro 'message' es requerido"}

        session_id = params.get("session_id")
        agent_id = params.get("agent_id")
        max_retries = params.get("max_retries", 3)
        timeout = params.get("timeout", 60)

        # Crear servicio
        service = ElevenLabsService()

        # Ejecutar chat (convertir async a sync)
        loop = asyncio.get_event_loop()
        if loop.is_running():
            # Si ya hay loop corriendo, crear uno nuevo
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        result = loop.run_until_complete(
            service.chat(
                message=message,
                agent_id=agent_id,
                session_id=session_id,
                max_retries=max_retries,
                timeout=timeout,
            )
        )

        return result

    except Exception as e:
        logger.error(f"Error en execute_request: {str(e)}")
        return {
            "status": "error",
            "error": str(e),
            "session_id": params.get("session_id", ""),
            "agent_response": "",
            "conversation_id": None,
            "audio_base64": None,
        }
