import boto3
import json
import uuid
import base64
import os
from datetime import datetime, timezone


def load_environment_variables():
    """
    Carga variables de entorno desde archivo .env si existe
    (útil para desarrollo local y Lambda con .env incluido)
    """
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    if os.path.exists(env_path):
        with open(env_path, "r") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    os.environ[key.strip()] = value.strip()


# Cargar variables de entorno al inicio
load_environment_variables()

# Configuración
BUCKET = "ilagentslogs"
EXPIRES_IN = 3600  # 1 hora

# Cliente S3 - Intenta usar credenciales del .env, sino usa IAM Role
aws_access_key = os.environ.get("AWS_ACCESS_KEY_ID")
aws_secret_key = os.environ.get("AWS_SECRET_ACCESS_KEY")
aws_region = os.environ.get("AWS_DEFAULT_REGION", "us-east-1")

# Si hay credenciales explícitas, úsalas. Si no, boto3 usa el IAM Role automáticamente
if aws_access_key and aws_secret_key:
    s3 = boto3.client(
        "s3",
        aws_access_key_id=aws_access_key,
        aws_secret_access_key=aws_secret_key,
        region_name=aws_region,
    )
else:
    # Modo IAM Role (recomendado para Lambda)
    s3 = boto3.client("s3", region_name=aws_region)


def execute_upload_to_s3(params):
    """
    Sube HTML a S3 y genera URL presignada

    Args:
        params: Puede ser:
            - dict con 'body' (de API Gateway)
            - string con HTML directo
            - None (retorna error)

    Returns:
        dict con 'status', 'url' y 'key'
    """
    html_report = None

    # 1️⃣ API Gateway / Lambda URL
    if isinstance(params, dict) and "body" in params:
        html_report = params["body"]

        if params.get("isBase64Encoded"):
            html_report = base64.b64decode(html_report).decode("utf-8")

    # 2️⃣ Invoke directo (string plano)
    elif isinstance(params, str):
        html_report = params

    # 3️⃣ Validación
    if not html_report or not isinstance(html_report, str):
        return {"error": "no_html_body"}

    # 4️⃣ Guardar en S3
    reporte_id = uuid.uuid4().hex
    fecha = datetime.now(timezone.utc).strftime("%Y/%m/%d")
    key = f"reportes/{fecha}/{reporte_id}.html"

    s3.put_object(
        Bucket=BUCKET,
        Key=key,
        Body=html_report.encode("utf-8"),
        ContentType="text/html",
    )

    # 5️⃣ Generar URL presignada
    public_url = f"https://{BUCKET}.s3-us-west-2.amazonaws.com/{key}"


    return {"status": "ok", "url": public_url, "key": key}