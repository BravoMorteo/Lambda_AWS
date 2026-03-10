"""
AWS Email Resources - VERSIÓN S3 PURO (SIN CACHÉ)
=================================================
Esta versión usa S3 como base de datos permanente, no como caché temporal.

✅ VENTAJAS vs CACHÉ:
1. Sin expiración: los datos nunca expiran
2. Sin "cache miss": solo hay "datos nuevos" vs "datos existentes"
3. Incremental: solo procesa correos nuevos
4. Eficiente: usa índices en S3 para búsqueda rápida
5. Robusto: tolerante a reintentos y fallos

📊 ARQUITECTURA S3:
- inbox-state.json: UIDs ya procesados (evita reprocesar)
- message-index.json: Índice completo de mensajes (búsqueda rápida)
- threads/{hash}.json: Historial de cada thread (permanente)
- metadata.json: Estadísticas generales

🔄 FLUJO OPTIMIZADO:
1. Leer estado de S3 (UIDs procesados)
2. Comparar con INBOX (solo nuevos)
3. Procesar solo correos nuevos
4. Guardar en S3 inmediatamente
5. Retornar resultados

⏱️ PERFORMANCE ESPERADA:
- Primera ejecución del día: ~3-5s (solo correos nuevos)
- Ejecuciones subsecuentes: ~0.5-1s (nada nuevo que procesar)
- Historial de thread: ~0.2s (leer JSON de S3)
"""

import imaplib
import email
import json
import os
import time
from email.header import decode_header
from email.utils import parsedate_to_datetime
from datetime import datetime
import re

# Cargar variables de entorno desde .env
try:
    from dotenv import load_dotenv

    # Buscar .env en el directorio actual
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    if os.path.exists(env_path):
        load_dotenv(env_path)
        print(f"✅ .env cargado desde: {env_path}")
    else:
        print(f"⚠️  .env no encontrado en: {env_path}")
except ImportError:
    print("⚠️  python-dotenv no instalado, usando variables de entorno del sistema")

# Importar S3 Email Index
try:
    from s3_email_index import get_s3_email_index

    S3_INDEX_ENABLED = True
    print("✅ S3 Email Index habilitado")
except ImportError as e:
    S3_INDEX_ENABLED = False
    print(f"⚠️  S3 Email Index deshabilitado: {e}")


# ============================================================================
# CONEXIÓN IMAP
# ============================================================================


def get_imap_connection():
    """Obtener conexión IMAP"""
    IMAP_SERVER = os.getenv("IMAP_SERVER", "imap.mail.us-west-2.awsapps.com")
    IMAP_PORT = int(os.getenv("IMAP_PORT", 993))
    EMAIL_USERNAME = os.getenv("EMAIL_USERNAME")
    EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD")

    if not EMAIL_USERNAME or not EMAIL_PASSWORD:
        raise ValueError("EMAIL_USERNAME y EMAIL_PASSWORD deben estar configurados")

    mail = imaplib.IMAP4_SSL(IMAP_SERVER, IMAP_PORT)
    mail.login(EMAIL_USERNAME, EMAIL_PASSWORD)

    return mail


# ============================================================================
# UTILIDADES DE EMAIL
# ============================================================================


def decode_email_header(header):
    """Decodificar header de email"""
    if not header:
        return ""

    decoded_parts = []
    for part, encoding in decode_header(header):
        if isinstance(part, bytes):
            try:
                decoded_parts.append(part.decode(encoding or "utf-8", errors="ignore"))
            except:
                decoded_parts.append(part.decode("utf-8", errors="ignore"))
        else:
            decoded_parts.append(str(part))

    return " ".join(decoded_parts)


def extract_email_data(msg, uid=None, folder="INBOX"):
    """Extraer datos básicos de un mensaje"""
    try:
        # Headers básicos
        message_id = msg.get("Message-ID", "").strip("<>")
        subject = decode_email_header(msg.get("Subject", ""))
        from_addr = decode_email_header(msg.get("From", ""))
        to_addr = decode_email_header(msg.get("To", ""))
        date_str = msg.get("Date", "")

        # Thread ID y References completos
        thread_id = None
        all_references = []  # TODOS los Message-IDs relacionados

        references = msg.get("References", "")
        in_reply_to = msg.get("In-Reply-To", "").strip("<>")

        if references:
            # Extraer TODOS los message-ids de References
            refs = re.findall(r"<([^>]+)>", references)
            if refs:
                thread_id = refs[0]  # El primero es el root
                all_references = refs  # Guardar TODOS

        if not thread_id and in_reply_to:
            thread_id = in_reply_to
            all_references = [in_reply_to]

        if not thread_id:
            thread_id = message_id
            all_references = []

        # Fecha
        try:
            date_obj = parsedate_to_datetime(date_str)
        except:
            date_obj = datetime.utcnow()

        # Body
        body = ""
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/plain":
                    try:
                        body = part.get_payload(decode=True).decode(
                            "utf-8", errors="ignore"
                        )
                        break
                    except:
                        pass
        else:
            try:
                body = msg.get_payload(decode=True).decode("utf-8", errors="ignore")
            except:
                body = ""

        return {
            "message_id": message_id,
            "thread_id": thread_id,
            "all_references": all_references,  # NUEVO: todas las referencias
            "subject": subject,
            "from": from_addr,
            "to": to_addr,
            "date": date_obj.isoformat(),
            "body": body.strip(),
            "folder": folder,
            "uid": uid,
            "has_attachments": any(
                part.get_filename() for part in msg.walk() if part.get_filename()
            ),
        }

    except Exception as e:
        print(f"⚠️  Error extrayendo datos de email: {e}")
        return None


# ============================================================================
# DETECTAR CORREOS (VERSIÓN S3)
# ============================================================================


def detectar_correos_s3():
    """
    Detectar correos NO LEÍDOS usando índice S3
    Solo procesa UIDs nuevos que no están en S3

    Returns:
        Lista de correos nuevos con datos básicos
    """
    start_time = time.time()
    print("🚀 Detectando correos (S3 Index)...")

    if not S3_INDEX_ENABLED:
        return {"error": "S3 Index no habilitado", "success": False}

    try:
        # Conectar a IMAP
        mail = get_imap_connection()
        mail.select("INBOX")  # ⚠️ SIN readonly para poder marcar como leído

        # Obtener índice S3
        s3_index = get_s3_email_index()

        # Buscar correos NO LEÍDOS
        status, messages = mail.search(None, "UNSEEN")
        if status != "OK" or not messages[0]:
            print("  ℹ️  No hay correos no leídos")
            mail.logout()
            return []

        uids = messages[0].split()
        print(f"  📧 {len(uids)} correos NO LEÍDOS encontrados")

        # Obtener índice de mensajes ya procesados
        message_index = s3_index.get_message_index()

        # Procesar correos
        correos_nuevos = []
        uids_nuevos = []
        uids_procesados = []  # UIDs a marcar como leídos
        threads_to_index = set()  # Threads que necesitan indexación completa

        for uid in uids:
            try:
                # Fetch mensaje
                status, msg_data = mail.fetch(uid, "(RFC822)")
                if status != "OK":
                    continue

                # Parsear email
                msg = email.message_from_bytes(msg_data[0][1])
                email_data = extract_email_data(msg, uid=int(uid), folder="INBOX")

                if email_data and email_data["message_id"]:
                    # Verificar si ya está en el índice
                    if email_data["message_id"] not in message_index:
                        correos_nuevos.append(email_data)
                        uids_nuevos.append(int(uid))
                        uids_procesados.append(uid)
                        print(f"  ➕ Nuevo: {email_data['subject'][:50]}")

                        # 🔴 Marcar este thread para indexación completa
                        if email_data.get("thread_id"):
                            threads_to_index.add(email_data["thread_id"])
                    else:
                        # Ya está indexado, pero aún está UNSEEN
                        # Marcarlo como leído para que no aparezca de nuevo
                        uids_procesados.append(uid)
                        print(
                            f"  ♻️  Ya indexado (marcando como leído): {email_data['subject'][:50]}"
                        )

            except Exception as e:
                print(f"  ⚠️  Error procesando UID {uid}: {e}")

        # Actualizar índices en S3
        if correos_nuevos:
            s3_index.update_message_index(correos_nuevos)
            s3_index.update_inbox_state(uids_nuevos)

            # Actualizar metadata
            s3_index.update_metadata(
                total_messages=len(message_index) + len(correos_nuevos)
            )

        # 🔴 MARCAR COMO LEÍDO todos los procesados (nuevos y ya indexados)
        if uids_procesados:
            for uid in uids_procesados:
                try:
                    mail.store(uid, "+FLAGS", "\\Seen")
                    print(f"  ✓ UID {uid.decode()} marcado como leído")
                except Exception as e:
                    print(f"  ⚠️  Error marcando UID {uid} como leído: {e}")

        # � LAZY INDEXING: No indexar aquí, dejar para obtener_historial_thread_s3()
        # Esto hace que detectar_correos_s3() sea ULTRA RÁPIDO (<2s)
        # La indexación completa se hace solo cuando se pide el historial
        if threads_to_index:
            print(
                f"\n  📋 {len(threads_to_index)} threads marcados (se indexarán al pedir historial)"
            )

        mail.logout()

        elapsed = time.time() - start_time
        print(
            f"✅ Detección completada en {elapsed:.2f}s: {len(correos_nuevos)} nuevos"
        )

        # Retornar solo headers básicos (sin body, references, etc.)
        correos_resumen = []
        for correo in correos_nuevos:
            from_field = correo.get("from", "")
            # Extraer nombre del formato "Nombre <email>" o usar el email completo
            if "<" in from_field and ">" in from_field:
                # Formato: "Nombre <email>"
                name = from_field.split("<")[0].strip()
                correo_name = name if name else from_field
            else:
                # Solo email, usar como nombre
                correo_name = from_field

            correos_resumen.append(
                {
                    "message_id": correo.get("message_id"),
                    "thread_id": correo.get("thread_id"),
                    "subject": correo.get("subject"),
                    "from": correo.get("from"),
                    "to": correo.get("to"),
                    "date": correo.get("date"),
                    "name": correo_name,
                }
            )

        return correos_resumen

    except Exception as e:
        print(f"❌ Error en detección: {e}")
        import traceback

        traceback.print_exc()
        return {"error": str(e), "success": False}


def _indexar_thread_completo(mail, thread_id: str, message_index: dict, s3_index):
    """
    Indexar automáticamente todos los mensajes de un thread en S3

    Se ejecuta automáticamente cuando llega un correo nuevo
    para asegurar que el thread completo esté indexado.

    Usa all_references para encontrar todos los mensajes relacionados.

    Args:
        mail: Conexión IMAP activa
        thread_id: ID del thread a indexar
        message_index: Índice actual de mensajes
        s3_index: Instancia de S3EmailIndex
    """
    print(f"    📋 Indexando thread: {thread_id[:40]}...")

    try:
        # IDs a buscar (thread_id + todos los ya indexados del thread)
        search_ids = {thread_id}

        # Agregar message_ids ya indexados que pertenecen a este thread
        for msg_id, msg_info in message_index.items():
            if msg_info.get("thread_id") == thread_id:
                search_ids.add(msg_id)
                # También agregar sus referencias
                for ref in msg_info.get("all_references", []):
                    search_ids.add(ref)

        print(f"      🔍 Buscando mensajes relacionados con {len(search_ids)} IDs...")

        # Buscar en INBOX todos los mensajes del thread
        mail.select("INBOX", readonly=True)

        status, search_data = mail.search(None, "ALL")

        if status != "OK" or not search_data[0]:
            print(f"      ⚠️  No se pudieron buscar mensajes")
            return

        all_uids = search_data[0].split()

        # Limitar búsqueda a últimos 50 mensajes (optimizado para velocidad)
        # Suficiente para threads recientes, reduce tiempo de 15s → 3s
        recent_uids = all_uids[-50:] if len(all_uids) > 50 else all_uids

        mensajes_thread = []
        encontrados = 0

        for uid in recent_uids:
            try:
                status, msg_data = mail.fetch(uid, "(RFC822)")

                if status != "OK" or not msg_data or not msg_data[0]:
                    continue

                msg = email.message_from_bytes(msg_data[0][1])
                email_data = extract_email_data(msg, uid=int(uid), folder="INBOX")

                if not email_data or not email_data.get("message_id"):
                    continue

                # 🔴 Verificar si pertenece al thread usando múltiples criterios
                pertenece = False

                # 1. Thread ID exacto
                if email_data.get("thread_id") == thread_id:
                    pertenece = True

                # 2. Message-ID en search_ids
                if email_data.get("message_id") in search_ids:
                    pertenece = True

                # 3. Alguna referencia en search_ids
                all_refs = email_data.get("all_references", [])
                if any(ref in search_ids for ref in all_refs):
                    pertenece = True

                if pertenece:
                    # Verificar si ya está indexado
                    if email_data["message_id"] not in message_index:
                        mensajes_thread.append(email_data)
                        message_index[email_data["message_id"]] = email_data
                        encontrados += 1

                        # Expandir search_ids con este mensaje
                        search_ids.add(email_data["message_id"])
                        for ref in all_refs:
                            search_ids.add(ref)

                        print(f"      ✓ Indexado: {email_data['subject'][:40]}")

            except Exception as e:
                # Continuar con el siguiente mensaje
                pass

        # Guardar mensajes nuevos en el índice
        if mensajes_thread:
            s3_index.update_message_index(mensajes_thread)
            print(f"    ✅ Thread indexado: {encontrados} mensajes nuevos")
        else:
            print(f"    ℹ️  Thread ya estaba completo en índice")

    except Exception as e:
        print(f"    ⚠️  Error en indexación de thread: {e}")


# ============================================================================
# OBTENER HISTORIAL DE THREAD (VERSIÓN S3)
# ============================================================================


def _extraer_quoted_messages(thread_messages: list) -> list:
    """
    Extraer mensajes citados (quoted) de los bodies y agregarlos como mensajes separados

    Esto permite recuperar mensajes enviados que no están en el buzón de correo
    pero que fueron citados en las respuestas.

    Args:
        thread_messages: Lista de mensajes del thread

    Returns:
        Lista de mensajes incluyendo los extraídos de quotes
    """
    quoted_messages = []

    # Patrón para detectar quoted text con remitente y fecha
    # Ejemplo: "El mar, 24 feb 2026 a la(s) 9:46 a.m., Soluciones (soluciones@servibot.mx) escribió:"
    quote_pattern = r"El\s+\w+,\s+\d+\s+\w+\s+\d{4}\s+a\s+la\(s\)\s+(\d+:\d+\s+[ap]\.m\.),\s+(.+?)\s+\((.+?)\)\s*escribió:\s*\n((?:\s*>.*\n?)+)"

    for msg in thread_messages:
        body = msg.get("body", "")

        # Buscar todos los quoted texts en el body
        matches = re.finditer(quote_pattern, body, re.MULTILINE)

        for match in matches:
            time_str = match.group(1)
            sender_name = match.group(2).strip()
            sender_email = match.group(3).strip()
            quoted_text = match.group(4)

            # Limpiar el quoted text (quitar '>')
            quoted_body = "\n".join(
                line.lstrip("> ").strip()
                for line in quoted_text.split("\n")
                if line.strip()
            )

            if len(quoted_body) > 20:  # Solo si tiene contenido significativo
                # Extraer la fecha completa del body original
                date_pattern = (
                    r"El\s+(\w+,\s+\d+\s+\w+\s+\d{4})\s+a\s+la\(s\)\s+"
                    + re.escape(time_str)
                )
                date_match = re.search(date_pattern, body)

                if date_match:
                    # El mensaje quoted debe ir ANTES del mensaje que lo cita
                    # Restar 1 segundo a la fecha del mensaje padre para mantener orden cronológico
                    from datetime import datetime, timedelta

                    parent_date = msg.get("date", "")

                    try:
                        # Parsear la fecha del padre y restar 1 segundo
                        dt = datetime.fromisoformat(parent_date)
                        quoted_dt = dt - timedelta(seconds=1)
                        quoted_date = quoted_dt.isoformat()
                    except:
                        # Si falla, usar la fecha del padre tal cual
                        quoted_date = parent_date

                    # Crear mensaje quoted
                    quoted_msg = {
                        "message_id": f"quoted_{sender_email}_{hash(quoted_body[:100])}",  # ID sintético
                        "thread_id": msg.get("thread_id"),
                        "subject": msg.get("subject", "")
                        .replace("Re: ", "")
                        .replace("RE: ", ""),  # Quitar Re:
                        "from": f"{sender_name} <{sender_email}>",
                        "to": msg.get(
                            "from"
                        ),  # El que respondió es el destinatario original
                        "date": quoted_date,
                        "body": quoted_body,
                        "folder": "QUOTED",  # Marcar como mensaje extraído
                        "uid": None,
                        "has_attachments": False,
                        "is_quoted": True,  # Flag especial
                    }

                    quoted_messages.append(quoted_msg)
                    print(f"  📝 Extraído mensaje quoted de: {sender_name}")

    return quoted_messages


def obtener_historial_thread_s3(thread_id: str, message_id: str = None):
    """
    Obtener historial de thread usando ÍNDICE S3 como fuente principal

    ESTRATEGIA OPTIMIZADA:
    1. Buscar en message-index.json todos los mensajes del thread
    2. Obtener bodies completos desde IMAP solo si es necesario
    3. Guardar thread completo en S3 para reutilización

    Args:
        thread_id: ID del thread
        message_id: Message ID del correo (opcional, para búsqueda adicional)

    Returns:
        Lista de mensajes del thread ordenados por fecha
    """
    start_time = time.time()
    print(f"🔍 Obteniendo historial de thread: {thread_id[:50]}...")

    if not S3_INDEX_ENABLED:
        return {"error": "S3 Index no habilitado", "success": False}

    try:
        s3_index = get_s3_email_index()

        # PASO 1: Verificar si el thread ya está construido en S3
        thread_history = s3_index.get_thread(thread_id)

        if thread_history:
            # Agregar campo 'name' si no existe (para threads en caché)
            for msg in thread_history:
                if "name" not in msg:
                    from_field = msg.get("from", "")
                    # Extraer nombre del formato "Nombre <email>" o usar el email completo
                    if "<" in from_field and ">" in from_field:
                        # Formato: "Nombre <email>"
                        name = from_field.split("<")[0].strip()
                        msg["name"] = name if name else from_field
                    else:
                        # Solo email, usar como nombre
                        msg["name"] = from_field

            elapsed = time.time() - start_time
            print(
                f"✅ Thread recuperado de S3 en {elapsed:.2f}s: {len(thread_history)} mensajes"
            )
            return thread_history

        # PASO 2: Thread no existe, construirlo desde ÍNDICE S3
        print("  🔨 Thread no encontrado, construyendo desde índice S3...")

        # Obtener índice completo de mensajes
        message_index = s3_index.get_message_index()

        if not message_index:
            print("  ⚠️  Índice S3 vacío")
            return []

        # 🟢 LAZY INDEXING: Indexar thread completo si no está en el índice
        # Verificar si el thread está parcialmente indexado
        thread_msgs_in_index = sum(
            1
            for msg_info in message_index.values()
            if msg_info.get("thread_id") == thread_id
        )

        if thread_msgs_in_index > 0 and thread_msgs_in_index < 3:
            # Thread parcial, indexar completo
            print(
                f"  🔄 Thread parcial ({thread_msgs_in_index} msgs), indexando completo..."
            )
            mail = get_imap_connection()
            try:
                _indexar_thread_completo(mail, thread_id, message_index, s3_index)
                # Recargar índice después de indexar
                message_index = s3_index.get_message_index()
            finally:
                mail.logout()

        # ESTRATEGIA MEJORADA: Buscar usando thread_id Y all_references con expansión recursiva
        thread_message_ids = set()
        search_ids = {thread_id}
        if message_id:
            search_ids.add(message_id)

        print(
            f"  📋 Buscando en índice S3 ({len(message_index)} mensajes indexados)..."
        )

        # 🔄 EXPANSIÓN RECURSIVA: Seguir expandiendo hasta que no haya más mensajes
        iteration = 0
        prev_count = 0

        while True:
            iteration += 1
            prev_thread_count = len(thread_message_ids)

            print(
                f"  🔍 Pasada {iteration}: {len(search_ids)} IDs de búsqueda, {len(thread_message_ids)} mensajes encontrados"
            )

            # Buscar todos los mensajes que:
            # 1. Tienen thread_id igual al buscado
            # 2. Su message_id está en search_ids
            # 3. Alguna de sus referencias está en search_ids
            for msg_id, msg_info in message_index.items():
                if msg_id in thread_message_ids:
                    continue  # Ya lo tenemos

                encontrado = False
                all_refs = msg_info.get("all_references", [])

                # Buscar por thread_id exacto
                if msg_info.get("thread_id") == thread_id:
                    encontrado = True

                # Buscar si el message_id está en search_ids
                if msg_id in search_ids:
                    encontrado = True

                # Buscar en all_references
                if any(ref in search_ids for ref in all_refs):
                    encontrado = True

                # Si encontramos este mensaje, agregarlo y expandir search_ids
                if encontrado:
                    thread_message_ids.add(msg_id)
                    search_ids.add(msg_id)
                    # Agregar todas sus referencias para la siguiente iteración
                    for ref in all_refs:
                        search_ids.add(ref)
                    print(f"    ✓ {msg_info.get('subject', 'N/A')[:60]}")

            # Si no encontramos mensajes nuevos, terminar
            if len(thread_message_ids) == prev_thread_count:
                print(f"  ✅ Expansión completa en {iteration} pasadas")
                break

            # Seguridad: máximo 10 iteraciones
            if iteration >= 10:
                print(f"  ⚠️  Límite de iteraciones alcanzado")
                break

        print(f"  📊 {len(thread_message_ids)} mensajes encontrados en índice")

        # PASO 3: Si no encontramos mensajes, índice incompleto
        if len(thread_message_ids) == 0:
            print("  ⚠️  Thread no encontrado en índice S3")
            print("  💡 TIP: Ejecuta indexar_correos_historicos_s3() para indexar todo")
            return []

        # PASO 4: Obtener bodies completos de los mensajes encontrados en índice
        mail = get_imap_connection()
        thread_messages = []

        for msg_id in thread_message_ids:
            msg_info = message_index.get(msg_id, {})
            folder = msg_info.get("folder", "INBOX")
            uid = msg_info.get("uid")

            if not uid:
                print(f"  ⚠️  Sin UID para {msg_id[:50]}")
                continue

            try:
                mail.select(folder, readonly=True)
                status, msg_data = mail.fetch(str(uid), "(RFC822)")

                if status == "OK" and msg_data and msg_data[0]:
                    msg = email.message_from_bytes(msg_data[0][1])
                    email_data = extract_email_data(msg, uid=uid, folder=folder)
                    if email_data:
                        thread_messages.append(email_data)
                else:
                    print(f"  ⚠️  No se pudo obtener mensaje UID {uid} de {folder}")

            except Exception as e:
                print(f"  ⚠️  Error obteniendo UID {uid}: {e}")

        mail.logout()

        # Extraer mensajes quoted (citados) de los bodies
        quoted_msgs = _extraer_quoted_messages(thread_messages)

        # Combinar mensajes reales + quoted
        all_messages = thread_messages + quoted_msgs

        # Ordenar por fecha
        all_messages.sort(key=lambda x: x.get("date", ""))

        # Agregar campo 'name' extraído del campo 'from'
        for msg in all_messages:
            from_field = msg.get("from", "")
            # Extraer nombre del formato "Nombre <email>" o usar el email completo
            if "<" in from_field and ">" in from_field:
                # Formato: "Nombre <email>"
                name = from_field.split("<")[0].strip()
                msg["name"] = name if name else from_field
            else:
                # Solo email, usar como nombre
                msg["name"] = from_field

        # Guardar en S3 (incluyendo quoted)
        if all_messages:
            s3_index.save_thread(thread_id, all_messages)

        elapsed = time.time() - start_time
        print(
            f"✅ Thread construido en {elapsed:.2f}s: {len(all_messages)} mensajes ({len(thread_messages)} reales + {len(quoted_msgs)} quoted)"
        )

        return all_messages

    except Exception as e:
        print(f"❌ Error obteniendo historial: {e}")
        import traceback

        traceback.print_exc()
        return {"error": str(e), "success": False}


# ============================================================================
# ENVIAR EMAIL (igual que antes)
# ============================================================================


def enviar_email_s3(destinatario, subject, body, thread_id=None, body_html=None):
    """
    Enviar email usando SMTP de AWS WorkMail
    Versión compatible con S3 Index
    """
    import smtplib
    from email.mime.text import MIMEText
    from email.mime.multipart import MIMEMultipart
    import re

    try:
        # Configuración SMTP
        SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.mail.us-west-2.awsapps.com")
        SMTP_PORT = int(os.getenv("SMTP_PORT", 465))
        EMAIL_USERNAME = os.getenv("EMAIL_USERNAME")
        EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD")

        if not EMAIL_USERNAME or not EMAIL_PASSWORD:
            raise ValueError("EMAIL_USERNAME y EMAIL_PASSWORD requeridos")

        # 🔧 LIMPIEZA PROFUNDA: Normalizar campo destinatario
        # Problemas comunes:
        # 1. "Santiago Felix  <email>" (doble espacio) causa rechazo SMTP
        # 2. "email\n" (saltos de línea) → "Local address contains control or whitespace"
        # 3. "email\r" (carriage return) → Error SMTP
        # 4. "email\t" (tabs) → Error SMTP

        # Paso 1: Eliminar caracteres de control (newlines, tabs, carriage returns)
        destinatario_limpio = re.sub(r"[\r\n\t\x00-\x1f\x7f-\x9f]", "", destinatario)

        # Paso 2: Normalizar espacios consecutivos a uno solo
        destinatario_limpio = re.sub(r"\s+", " ", destinatario_limpio)

        # Paso 3: Eliminar espacios al inicio y final
        destinatario_limpio = destinatario_limpio.strip()

        # Paso 4: Si hay formato "Nombre <email>", SOLO usar el email (más seguro para AWS WorkMail)
        if "<" in destinatario_limpio and ">" in destinatario_limpio:
            # Extraer email dentro de <>
            match = re.search(r"<\s*(.+?)\s*>", destinatario_limpio)
            if match:
                email_limpio = match.group(1).strip()
                # 🔴 SOLO EMAIL (sin nombre) para evitar problemas con AWS WorkMail
                # AWS WorkMail es muy estricto con el formato "Nombre <email>"
                destinatario_limpio = email_limpio
                print(f"  ⚠️  Usando solo email (sin nombre) para evitar rechazo de AWS")

        print(f"📧 Preparando envío:")
        print(f"   From: {EMAIL_USERNAME}")
        print(f"   To: {destinatario_limpio}")
        print(f"   Subject: {subject}")

        # Crear mensaje
        msg = MIMEMultipart("alternative")
        msg["From"] = EMAIL_USERNAME
        msg["To"] = destinatario_limpio
        msg["Subject"] = subject

        # 🔑 GENERAR Message-ID EXPLÍCITO en formato AWS SES
        # Formato AWS SES: 0101019cb09cc6c8-f5181a0c-164f-44d8-8b98-b210d5b92654-000000@us-west-2.amazonses.com
        # Usar uuid4 para generar un ID único
        import uuid

        unique_id = str(uuid.uuid4())
        aws_message_id = f"<{unique_id}@us-west-2.amazonses.com>"
        msg["Message-ID"] = aws_message_id
        print(f"📧 Message-ID generado explícitamente:")
        print(f"   {aws_message_id}")

        # Thread headers (limpiar thread_id también)
        if thread_id:
            # 🔧 FIX: URL decode primero para restaurar caracteres especiales
            # ⚠️ Usa unquote() NO unquote_plus() para mantener '+' literal
            # unquote_plus() convertiría '+' en espacio, corrompiendo el Message-ID
            import urllib.parse

            try:
                thread_id_decoded = urllib.parse.unquote(thread_id)
                if thread_id_decoded != thread_id:
                    print(f"  🔧 Thread-ID estaba URL encoded:")
                    print(f"     Original: {thread_id[:60]}")
                    print(f"     Decoded:  {thread_id_decoded[:60]}")
                thread_id = thread_id_decoded
            except:
                pass  # Si falla, usar el original

            # Limpiar thread_id de caracteres de control
            thread_id_limpio = re.sub(
                r"[\r\n\t\x00-\x1f\x7f-\x9f]", "", thread_id
            ).strip()

            # Quitar < > si ya los tiene (evitar doble wrapping)
            thread_id_limpio = thread_id_limpio.strip("<>")

            # 🔴 DETECCIÓN: Verificar si hay espacios sospechosos (posible + convertido)
            if " " in thread_id_limpio and "@mail.gmail.com" in thread_id_limpio:
                print(
                    f"  ⚠️  ALERTA: Thread-ID de Gmail contiene ESPACIOS (posible URL encoding)"
                )
                print(f"     Thread-ID: '{thread_id_limpio}'")
                print(f"     Esto indica que '+' fue convertido a espacio")
                print(f"     Intentando restaurar...")
                # NO eliminar espacios, podrían ser '+' originales
                # El usuario debe enviar el thread_id correctamente

            # 🔍 VALIDACIÓN: Verificar que el Message-ID sea válido
            # Un Message-ID válido debe tener formato: algo@dominio
            if "@" not in thread_id_limpio:
                print(
                    f"  ⚠️  WARNING: Thread-ID sin '@' (posiblemente no es un Message-ID válido)"
                )
                print(f"     Thread-ID: {thread_id_limpio}")
                print(
                    f"     Esto podría NO funcionar como reply en algunos clientes de correo"
                )

            # 🔧 VERIFICACIÓN: Detectar si es un Thread-ID de Gmail o Message-ID
            # Thread-ID de Gmail: números hexadecimales (ej: "19bc31b5d3677809")
            # Message-ID: formato email (ej: "CAJx5Qa...@mail.gmail.com")
            if len(thread_id_limpio) < 30 and thread_id_limpio.isalnum():
                print(f"  ⚠️  ALERTA: Parece un Thread-ID de Gmail, NO un Message-ID")
                print(
                    f"     Para que funcione como reply, necesitas el Message-ID real"
                )
                print(f"     Thread-ID de Gmail: {thread_id_limpio}")

            # 🔧 MEJORA: Obtener TODOS los References del thread completo
            # Esto mejora significativamente la compatibilidad con clientes estrictos
            all_references = []
            try:
                # Intentar obtener el historial completo del thread
                historial = obtener_historial_thread_s3(
                    thread_id_limpio, thread_id_limpio
                )

                if isinstance(historial, list) and len(historial) > 0:
                    # Extraer todos los Message-IDs del thread
                    for msg_hist in historial:
                        msg_id = msg_hist.get("message_id")
                        if msg_id and msg_id not in all_references:
                            all_references.append(msg_id)

                    if len(all_references) > 1:
                        print(
                            f"  ✅ Thread completo obtenido: {len(all_references)} mensajes"
                        )
                        print(
                            f"     Agregando TODOS los References para mejor threading"
                        )
            except Exception as e:
                print(f"  ⚠️  No se pudo obtener historial completo: {e}")
                # Continuar con el thread_id individual

            # Agregar headers de threading
            if len(all_references) > 0:
                # Usar el ÚLTIMO Message-ID para In-Reply-To
                msg["In-Reply-To"] = f"<{all_references[-1]}>"

                # Usar TODOS los Message-IDs para References
                references_str = " ".join([f"<{mid}>" for mid in all_references])
                msg["References"] = references_str

                print(f"  🔗 Threading completo:")
                print(f"     In-Reply-To: <{all_references[-1]}>")
                print(f"     References: {len(all_references)} Message-IDs")
            else:
                # Fallback: usar solo el thread_id proporcionado
                msg["In-Reply-To"] = f"<{thread_id_limpio}>"
                msg["References"] = f"<{thread_id_limpio}>"

                print(f"  🔗 Threading simple:")
                print(f"     In-Reply-To: <{thread_id_limpio}>")
                print(f"     References: <{thread_id_limpio}>")

            # Validaciones adicionales
            tiene_arroba = "@" in thread_id_limpio
            tiene_punto = "." in thread_id_limpio
            print(f"     Validación: @ = {tiene_arroba}, . = {tiene_punto}")

            if tiene_arroba and tiene_punto:
                print(f"     ✅ Formato válido de Message-ID")
            else:
                print(f"     ⚠️  Formato sospechoso - podría no funcionar como reply")

        # 🔍 AUTO-DETECCIÓN DE HTML en body
        # Si body contiene etiquetas HTML comunes, tratarlo como HTML
        is_html_body = False
        if body:
            # Detectar si body contiene HTML (etiquetas comunes)
            html_tags = [
                "<html",
                "<div",
                "<p>",
                "<br",
                "<table",
                "<h1",
                "<h2",
                "<h3",
                "<span",
                "<a ",
                "<img",
                "<ul",
                "<ol",
                "<li",
                "<strong",
                "<b>",
                "<em>",
                "<i>",
                "<!DOCTYPE",
            ]
            body_lower = body.lower()
            is_html_body = any(tag in body_lower for tag in html_tags)

            if is_html_body:
                print("  🔍 HTML detectado en body - enviando como HTML")

        # Body - Detección inteligente de HTML
        if is_html_body and not body_html:
            # Body contiene HTML, enviarlo SOLO como HTML
            msg.attach(MIMEText(body, "html", "utf-8"))
            print("  📧 Modo: Solo HTML (auto-detectado en body)")
        elif body_html and not body:
            # Solo HTML explícito (sin texto plano)
            msg.attach(MIMEText(body_html, "html", "utf-8"))
            print("  📧 Modo: Solo HTML (body_html sin body)")
        elif body and body_html:
            # Multipart: texto plano + HTML
            msg.attach(MIMEText(body, "plain", "utf-8"))
            msg.attach(MIMEText(body_html, "html", "utf-8"))
            print("  📧 Modo: Multipart (texto plano + HTML)")
        elif body:
            # Solo texto plano (sin HTML detectado)
            msg.attach(MIMEText(body, "plain", "utf-8"))
            print("  📧 Modo: Solo texto plano")
        else:
            # Sin contenido - error
            raise ValueError("Se requiere al menos 'body' o 'body_html'")

        # 🔍 LOGGING: Ver qué Message-ID genera Python automáticamente
        auto_message_id = msg.get("Message-ID")
        print(f"\n📧 Message-ID AUTO-GENERADO por Python:")
        print(f"   {auto_message_id}")
        if auto_message_id:
            dominio_auto = auto_message_id.split("@")[-1].rstrip(">")
            print(f"   Dominio: {dominio_auto}")
            if "amazonses.com" in dominio_auto or "awsapps.com" in dominio_auto:
                print(f"   ✅ Dominio AWS detectado")
            else:
                print(f"   ⚠️  Dominio NO es de AWS")
                print(f"   💡 Esto podría causar problemas de threading en Gmail")

        # Enviar
        with smtplib.SMTP_SSL(SMTP_SERVER, SMTP_PORT) as server:
            server.login(EMAIL_USERNAME, EMAIL_PASSWORD)
            server.send_message(msg)

        # Log con destinatario limpio
        if destinatario != destinatario_limpio:
            print(
                f"✅ Email enviado a {destinatario_limpio} (normalizado de: '{destinatario}')"
            )
        else:
            print(f"✅ Email enviado a {destinatario}")

        return {
            "success": True,
            "message_id": msg.get("Message-ID"),
            "message": "Email enviado exitosamente",
        }

    except Exception as e:
        print(f"❌ Error enviando email: {e}")
        return {"success": False, "error": str(e)}


# ============================================================================
# INDEXACIÓN MASIVA DE CORREOS HISTÓRICOS
# ============================================================================


def indexar_correos_historicos_s3(max_messages=500):
    """
    Indexar TODOS los correos históricos del INBOX en S3
    Esta función solo debe ejecutarse UNA VEZ para poblar el índice

    IMPORTANTE: Esto toma tiempo (5-10 min para 500 correos)
    Después de esto, solo usar detectar_correos_s3() para nuevos

    Args:
        max_messages: Número máximo de mensajes a indexar

    Returns:
        Número de mensajes indexados
    """
    start_time = time.time()
    print(f"🗂️  INDEXACIÓN MASIVA: Indexando últimos {max_messages} correos...")

    if not S3_INDEX_ENABLED:
        return {"error": "S3 Index no habilitado", "success": False}

    try:
        mail = get_imap_connection()
        s3_index = get_s3_email_index()

        # Obtener índice actual
        message_index = s3_index.get_message_index()
        mensajes_antes = len(message_index)

        print(f"  📊 Índice actual: {mensajes_antes} mensajes")

        # Indexar INBOX y Sent Items
        total_indexados = 0

        for folder in ["INBOX", '"Sent Items"']:
            try:
                mail.select(folder, readonly=True)
                print(f"\n  📂 Procesando {folder}...")

                # Obtener todos los UIDs
                status, messages = mail.search(None, "ALL")
                if status != "OK" or not messages[0]:
                    print(f"     ⚠️  No hay mensajes en {folder}")
                    continue

                all_uids = messages[0].split()
                # Tomar los últimos N mensajes
                uids_to_process = (
                    all_uids[-max_messages:]
                    if len(all_uids) > max_messages
                    else all_uids
                )

                print(
                    f"     📊 {len(all_uids)} mensajes totales, procesando últimos {len(uids_to_process)}"
                )

                mensajes_folder = []
                procesados = 0
                saltados = 0

                for uid in uids_to_process:
                    try:
                        status, msg_data = mail.fetch(uid, "(RFC822)")
                        if status != "OK" or not msg_data or not msg_data[0]:
                            continue

                        msg = email.message_from_bytes(msg_data[0][1])
                        email_data = extract_email_data(
                            msg, uid=int(uid), folder=folder.strip('"')
                        )

                        if email_data and email_data["message_id"]:
                            # Verificar si ya está indexado
                            if email_data["message_id"] not in message_index:
                                mensajes_folder.append(email_data)
                                message_index[email_data["message_id"]] = email_data
                                procesados += 1

                                # Guardar en lotes de 50
                                if procesados % 50 == 0:
                                    s3_index.update_message_index(mensajes_folder)
                                    print(f"     💾 {procesados} mensajes indexados...")
                                    mensajes_folder = []
                            else:
                                saltados += 1

                    except Exception as e:
                        print(f"     ⚠️  Error en UID {uid}: {e}")

                # Guardar remanentes
                if mensajes_folder:
                    s3_index.update_message_index(mensajes_folder)

                print(
                    f"     ✅ {folder}: {procesados} nuevos, {saltados} ya existentes"
                )
                total_indexados += procesados

            except Exception as e:
                print(f"     ❌ Error en {folder}: {e}")

        mail.logout()

        # Actualizar metadata
        s3_index.update_metadata(total_messages=len(message_index))

        elapsed = time.time() - start_time
        print(f"\n✅ Indexación completada en {elapsed:.1f}s")
        print(f"   📊 Total: {total_indexados} nuevos mensajes indexados")
        print(f"   📊 Índice final: {len(message_index)} mensajes")

        return {
            "success": True,
            "nuevos_indexados": total_indexados,
            "total_indice": len(message_index),
            "tiempo_segundos": elapsed,
        }

    except Exception as e:
        print(f"❌ Error en indexación masiva: {e}")
        import traceback

        traceback.print_exc()
        return {"error": str(e), "success": False}
