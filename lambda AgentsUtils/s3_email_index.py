"""
S3 Email Index - Sistema de índices persistentes en S3
======================================================
En lugar de usar caché temporal, S3 se convierte en la fuente de verdad:

✅ VENTAJAS:
1. Sin caché: todo persiste permanentemente en S3
2. Índices eficientes: búsqueda rápida sin escanear IMAP
3. Sin expiración: los datos permanecen hasta que se borren explícitamente
4. Sin fallos: no hay "cache miss", solo "dato nuevo"
5. Incremental: solo procesa correos nuevos

📊 ARQUITECTURA:
- message-ids.json: Lista completa de Message-IDs procesados
- threads/{thread_id}.json: Historial completo de cada thread
- inbox-state.json: Estado actual del INBOX (UIDs procesados)
- metadata.json: Metadatos y estadísticas

🔄 FLUJO:
1. Leer inbox-state.json de S3
2. Comparar con INBOX actual (solo nuevos UIDs)
3. Procesar solo correos nuevos
4. Actualizar índices en S3
5. Retornar resultados
"""

import json
import hashlib
import os
from datetime import datetime

# Cargar variables de entorno desde .env
try:
    from dotenv import load_dotenv

    # Buscar .env en el directorio actual
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    if os.path.exists(env_path):
        load_dotenv(env_path)
        print(f"✅ .env cargado en s3_email_index desde: {env_path}")
except ImportError:
    pass  # python-dotenv no instalado
from typing import Dict, List, Optional
import imaplib
import email
from email.utils import parsedate_to_datetime

try:
    import boto3

    BOTO3_AVAILABLE = True
except ImportError:
    BOTO3_AVAILABLE = False
    print("⚠️  boto3 no disponible, usando modo mock")


class S3EmailIndex:
    """Índice de emails persistente en S3 (sin caché temporal)"""

    def __init__(self, bucket_name="ilagentslogs", prefix="channel-email-v2"):
        self.bucket_name = bucket_name
        self.prefix = prefix

        # Cargar credenciales
        self._load_env_credentials()

        # Crear cliente S3
        if BOTO3_AVAILABLE:
            self.s3_client = boto3.client(
                "s3",
                aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
                aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
                region_name=os.getenv("AWS_DEFAULT_REGION", "us-east-1"),
            )
            print(f"✅ S3EmailIndex inicializado: s3://{bucket_name}/{prefix}/")
        else:
            self.s3_client = None
            print("⚠️  S3EmailIndex en modo mock (sin boto3)")

    def _load_env_credentials(self):
        """Cargar credenciales desde .env si existe"""
        env_path = os.path.join(os.path.dirname(__file__), ".env")
        if os.path.exists(env_path):
            with open(env_path, "r") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        key, value = line.split("=", 1)
                        os.environ[key.strip()] = value.strip()

    def _s3_key(self, path):
        """Construir key de S3"""
        return f"{self.prefix}/{path}"

    def _read_json_from_s3(self, key: str, default=None):
        """Leer JSON desde S3"""
        if not self.s3_client:
            return default

        try:
            response = self.s3_client.get_object(Bucket=self.bucket_name, Key=key)
            data = json.loads(response["Body"].read().decode("utf-8"))
            return data
        except self.s3_client.exceptions.NoSuchKey:
            return default
        except Exception as e:
            print(f"⚠️  Error leyendo {key}: {e}")
            return default

    def _write_json_to_s3(self, key: str, data: dict):
        """Escribir JSON a S3"""
        if not self.s3_client:
            print(f"⚠️  Mock: escribiría {key}")
            return False

        try:
            self.s3_client.put_object(
                Bucket=self.bucket_name,
                Key=key,
                Body=json.dumps(data, indent=2, default=str),
                ContentType="application/json",
            )
            return True
        except Exception as e:
            print(f"❌ Error escribiendo {key}: {e}")
            return False

    # ========================================================================
    # INBOX STATE - Estado persistente del INBOX
    # ========================================================================

    def get_inbox_state(self) -> Dict[str, any]:
        """
        Obtener estado actual del INBOX desde S3

        Returns:
            {
                "processed_uids": [1, 2, 3, ...],  # UIDs ya procesados
                "last_update": "2026-02-20T...",
                "total_processed": 123
            }
        """
        key = self._s3_key("inbox-state.json")
        state = self._read_json_from_s3(
            key,
            default={"processed_uids": [], "last_update": None, "total_processed": 0},
        )
        return state

    def update_inbox_state(self, new_uids: List[int]):
        """Actualizar estado del INBOX con nuevos UIDs procesados"""
        state = self.get_inbox_state()

        # Agregar nuevos UIDs (sin duplicados)
        existing = set(state["processed_uids"])
        new_set = set(new_uids)
        updated = existing | new_set

        state["processed_uids"] = sorted(list(updated))
        state["last_update"] = datetime.utcnow().isoformat()
        state["total_processed"] = len(state["processed_uids"])
        state["new_in_this_update"] = len(new_set - existing)

        # Guardar en S3
        key = self._s3_key("inbox-state.json")
        success = self._write_json_to_s3(key, state)

        if success:
            print(
                f"✅ INBOX state actualizado: {state['new_in_this_update']} nuevos UIDs"
            )

        return success

    def get_new_uids(self, mail: imaplib.IMAP4_SSL, folder="INBOX") -> List[int]:
        """
        Obtener solo UIDs nuevos que no han sido procesados

        Returns:
            Lista de UIDs nuevos
        """
        # Seleccionar folder
        mail.select(folder, readonly=True)

        # Obtener todos los UIDs del folder
        status, messages = mail.search(None, "ALL")
        if status != "OK" or not messages[0]:
            return []

        all_uids = [int(uid) for uid in messages[0].split()]

        # Obtener UIDs ya procesados desde S3
        state = self.get_inbox_state()
        processed_uids = set(state["processed_uids"])

        # Filtrar solo nuevos
        new_uids = [uid for uid in all_uids if uid not in processed_uids]

        print(f"📊 UIDs en {folder}: {len(all_uids)} total, {len(new_uids)} nuevos")

        return new_uids

    # ========================================================================
    # MESSAGE INDEX - Índice de todos los mensajes
    # ========================================================================

    def get_message_index(self) -> Dict[str, dict]:
        """
        Obtener índice completo de mensajes desde S3

        Returns:
            {
                "message-id-1": {
                    "uid": 123,
                    "folder": "INBOX",
                    "thread_id": "...",
                    "subject": "...",
                    "from": "...",
                    "date": "...",
                    "has_attachments": false
                },
                ...
            }
        """
        key = self._s3_key("message-index.json")
        index = self._read_json_from_s3(key, default={})
        return index

    def update_message_index(self, messages: List[dict]):
        """Actualizar índice con nuevos mensajes"""
        index = self.get_message_index()

        for msg in messages:
            message_id = msg.get("message_id")
            if message_id:
                index[message_id] = {
                    "uid": msg.get("uid"),
                    "folder": msg.get("folder", "INBOX"),
                    "thread_id": msg.get("thread_id"),
                    "all_references": msg.get("all_references", []),  # NUEVO
                    "subject": msg.get("subject"),
                    "from": msg.get("from"),
                    "date": msg.get("date"),
                    "has_attachments": msg.get("has_attachments", False),
                    "indexed_at": datetime.utcnow().isoformat(),
                }

        # Guardar en S3
        key = self._s3_key("message-index.json")
        success = self._write_json_to_s3(key, index)

        if success:
            print(f"✅ Message index actualizado: {len(messages)} mensajes")

        return success

    # ========================================================================
    # THREAD STORAGE - Almacenamiento permanente de threads
    # ========================================================================

    def get_thread(self, thread_id: str) -> Optional[List[dict]]:
        """Obtener historial de thread desde S3 (sin expiración)"""
        # Hash del thread_id para nombre de archivo
        thread_hash = hashlib.md5(thread_id.encode()).hexdigest()
        key = self._s3_key(f"threads/{thread_hash}.json")

        data = self._read_json_from_s3(key)
        if data:
            print(
                f"  ✅ Thread recuperado de S3: {len(data.get('messages', []))} mensajes"
            )
            return data.get("messages", [])

        return None

    def save_thread(self, thread_id: str, messages: List[dict]):
        """Guardar thread en S3 (permanente)"""
        thread_hash = hashlib.md5(thread_id.encode()).hexdigest()
        key = self._s3_key(f"threads/{thread_hash}.json")

        data = {
            "thread_id": thread_id,
            "messages": messages,
            "total_messages": len(messages),
            "last_update": datetime.utcnow().isoformat(),
            "thread_hash": thread_hash,
        }

        success = self._write_json_to_s3(key, data)

        if success:
            print(f"  💾 Thread guardado en S3: {len(messages)} mensajes")

        return success

    # ========================================================================
    # METADATA - Estadísticas y metadatos
    # ========================================================================

    def get_metadata(self) -> dict:
        """Obtener metadatos generales"""
        key = self._s3_key("metadata.json")
        return self._read_json_from_s3(
            key,
            default={
                "total_messages": 0,
                "total_threads": 0,
                "last_scan": None,
                "first_scan": None,
            },
        )

    def update_metadata(self, **kwargs):
        """Actualizar metadatos"""
        metadata = self.get_metadata()

        if metadata.get("first_scan") is None:
            metadata["first_scan"] = datetime.utcnow().isoformat()

        metadata["last_scan"] = datetime.utcnow().isoformat()
        metadata.update(kwargs)

        key = self._s3_key("metadata.json")
        return self._write_json_to_s3(key, metadata)


# ============================================================================
# SINGLETON
# ============================================================================

_index_instance = None


def get_s3_email_index():
    """Obtener instancia singleton del índice S3"""
    global _index_instance
    if _index_instance is None:
        _index_instance = S3EmailIndex()
    return _index_instance
