#!/bin/bash
#
# Deploy completo a Lambda - S3 Puro + Agente Ventas
#

set -e

echo "=================================="
echo "🚀 DEPLOY COMPLETO - LAMBDA"
echo "=================================="
echo ""
echo "Incluye:"
echo "  ✅ S3 Puro (sin caché)"
echo "  ✅ Agente de Ventas"
echo "  ✅ TTL 24h (fallback)"
echo ""

# Variables
FUNCTION_NAME="${LAMBDA_FUNCTION_NAME:-email-agent-lambda}"
REGION="${AWS_DEFAULT_REGION:-us-east-1}"

echo "📦 Configuración:"
echo "   Function: $FUNCTION_NAME"
echo "   Region: $REGION"
echo ""

# Verificar directorio
if [ ! -f "handler.py" ]; then
    echo "❌ Error: Ejecuta desde el directorio lambda/"
    exit 1
fi

# Crear directorio temporal
TEMP_DIR=$(mktemp -d)
echo "📁 Directorio temporal: $TEMP_DIR"
echo ""

# Listar archivos a incluir
echo "📋 Archivos a incluir:"
FILES=(
    "handler.py"
    "aws_email_s3_pure.py"
    "s3_email_index.py"
    "elevenlabs_resources.py"
    "gmail_resources.py"
)

for file in "${FILES[@]}"; do
    if [ -f "$file" ]; then
        echo "   ✅ $file"
        cp "$file" "$TEMP_DIR/"
    else
        echo "   ⚠️  $file (no encontrado, omitiendo)"
    fi
done

echo ""

# Crear zip
echo "📦 Creando archivo zip..."
cd "$TEMP_DIR"
zip -r lambda_deploy.zip . > /dev/null 2>&1
cd - > /dev/null

ZIP_FILE="$TEMP_DIR/lambda_deploy.zip"
ZIP_SIZE=$(du -h "$ZIP_FILE" | cut -f1)
echo "   ✅ Tamaño: $ZIP_SIZE"
echo ""

# Verificar AWS CLI
echo "🔐 Verificando AWS CLI..."
if ! aws sts get-caller-identity > /dev/null 2>&1; then
    echo "❌ Error: AWS CLI no configurado"
    rm -rf "$TEMP_DIR"
    exit 1
fi

AWS_ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
echo "   ✅ Account: $AWS_ACCOUNT"
echo ""

# Verificar función Lambda
echo "🔍 Verificando función Lambda..."
if ! aws lambda get-function --function-name "$FUNCTION_NAME" --region "$REGION" > /dev/null 2>&1; then
    echo "❌ Error: Función '$FUNCTION_NAME' no encontrada"
    echo ""
    echo "Crea la función primero o verifica el nombre."
    rm -rf "$TEMP_DIR"
    exit 1
fi

echo "   ✅ Función encontrada"
echo ""

# Mostrar configuración actual
TIMEOUT=$(aws lambda get-function-configuration --function-name "$FUNCTION_NAME" --region "$REGION" --query Timeout --output text)
MEMORY=$(aws lambda get-function-configuration --function-name "$FUNCTION_NAME" --region "$REGION" --query MemorySize --output text)

echo "⚙️  Configuración actual:"
echo "   Timeout: ${TIMEOUT}s"
echo "   Memory: ${MEMORY}MB"
echo ""

# Sugerir ajustes
if [ "$TIMEOUT" -lt 90 ]; then
    echo "⚠️  Recomendación: Aumentar timeout a 90s"
    read -p "¿Actualizar timeout a 90s? (y/n) " -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        aws lambda update-function-configuration \
            --function-name "$FUNCTION_NAME" \
            --region "$REGION" \
            --timeout 90 > /dev/null
        echo "   ✅ Timeout actualizado a 90s"
        echo ""
    fi
fi

# Confirmación
echo "🚀 Listo para deploy"
echo ""
echo "Se desplegarán:"
echo "  ✅ S3 Puro (aws_email_s3_pure.py)"
echo "  ✅ S3 Email Index (s3_email_index.py)"
echo "  ✅ Handler principal (handler.py)"
echo "  ✅ Recursos Gmail y ElevenLabs"
echo ""
read -p "¿Continuar con el deploy? (y/n) " -r
echo

if [[ ! $REPLY =~ ^[Yy]$ ]]; then
    echo "❌ Deploy cancelado"
    rm -rf "$TEMP_DIR"
    exit 0
fi

# Deploy
echo "🚀 Desplegando a Lambda..."
echo "   (esto puede tomar 10-30 segundos)"
echo ""

if aws lambda update-function-code \
    --function-name "$FUNCTION_NAME" \
    --region "$REGION" \
    --zip-file "fileb://$ZIP_FILE" > /dev/null 2>&1; then
    
    echo "✅ Deploy exitoso!"
    echo ""
    echo "📊 Funciones disponibles:"
    echo "   ✅ request_elevenLabs (agente principal)"
    echo "   ✅ demo_ventas (agente de ventas)"
    echo "   ✅ detectar_correos_aws (con caché TTL 24h)"
    echo "   ✅ obtener_historial_thread_aws (con caché TTL 24h)"
    echo "   ✅ enviar_email_aws"
    echo ""
    echo "🆕 Funciones S3 Puro (agregar en handler.py):"
    echo "   ⚠️  detectar_correos_aws_s3"
    echo "   ⚠️  obtener_historial_thread_aws_s3"
    echo ""
    
    # Limpiar
    rm -rf "$TEMP_DIR"
    
    # Test opcional
    echo "🧪 ¿Ejecutar test rápido? (y/n)"
    read -p "> " -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        echo "Testeando agente de ventas..."
        aws lambda invoke \
            --function-name "$FUNCTION_NAME" \
            --region "$REGION" \
            --payload '{"function":"demo_ventas","params":{"message":"Hola"}}' \
            response.json > /dev/null 2>&1
        
        if [ -f "response.json" ]; then
            echo ""
            echo "Respuesta:"
            cat response.json | python3 -m json.tool 2>/dev/null || cat response.json
            rm response.json
        fi
    fi
    
    echo ""
    echo "=================================="
    echo "✅ DEPLOY COMPLETADO"
    echo "=================================="
    echo ""
    echo "📝 Próximos pasos:"
    echo "   1. Verificar en AWS Lambda Console"
    echo "   2. Probar demo_ventas desde Zapier"
    echo "   3. Monitorear CloudWatch Logs"
    echo ""
    echo "📚 Documentación:"
    echo "   - COMPARACION_PERFORMANCE.md"
    echo "   - ARQUITECTURA_S3_PURO.md"
    echo "   - RESUMEN_COMPLETO.md"
    echo ""
    
else
    echo ""
    echo "❌ Error en el deploy"
    rm -rf "$TEMP_DIR"
    exit 1
fi
