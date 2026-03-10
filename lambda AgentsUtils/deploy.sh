#!/bin/bash

# ═══════════════════════════════════════════════════════════════════════
# DEPLOYMENT SCRIPT - LAMBDA S3 PURO
# ═══════════════════════════════════════════════════════════════════════

set -e  # Exit on error

# Colores
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo ""
echo "═══════════════════════════════════════════════════════════════════════"
echo "           🚀 DEPLOYING LAMBDA - S3 PURO VERSION"
echo "═══════════════════════════════════════════════════════════════════════"
echo ""

# Configuración
LAMBDA_FUNCTION_NAME="agentsUtils"
LAYER_ARN=$(cat layer_arn.txt 2>/dev/null || echo "")
REGION="us-east-1"
RUNTIME="python3.13"

if [ -z "$LAYER_ARN" ]; then
    echo -e "${RED}❌ Error: No se encontró layer_arn.txt${NC}"
    echo "   Ejecuta primero: ./deploy_layer.sh"
    exit 1
fi

echo -e "${BLUE}📋 Configuración:${NC}"
echo "   Function: $LAMBDA_FUNCTION_NAME"
echo "   Layer: $LAYER_ARN"
echo "   Region: $REGION"
echo "   Runtime: $RUNTIME"
echo ""

# ═══════════════════════════════════════════════════════════════════════
# 1. LIMPIAR ARCHIVOS PREVIOS
# ═══════════════════════════════════════════════════════════════════════

echo -e "${YELLOW}🧹 Limpiando archivos previos...${NC}"
rm -f lambda_function.zip
rm -rf __pycache__ .pytest_cache .mypy_cache
find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
find . -type f -name "*.pyc" -delete 2>/dev/null || true
echo -e "${GREEN}   ✓ Limpieza completada${NC}"
echo ""

# ═══════════════════════════════════════════════════════════════════════
# 2. CREAR PAQUETE LAMBDA (SOLO ARCHIVOS NECESARIOS)
# ═══════════════════════════════════════════════════════════════════════

echo -e "${YELLOW}📦 Creando paquete Lambda...${NC}"

# Archivos principales a incluir
FILES_TO_INCLUDE=(
    "handler.py"
    "aws_email_s3_pure.py"
    "s3_email_index.py"
    "gmail_resources.py"
    "elevenlabs_resources.py"
    "user_menu_History.py"
    "odoo_connect.py"
    ".env"
)

# Crear zip con solo los archivos necesarios
zip -q lambda_function.zip "${FILES_TO_INCLUDE[@]}"

echo -e "${GREEN}   ✓ Archivos incluidos:${NC}"
for file in "${FILES_TO_INCLUDE[@]}"; do
    if [ -f "$file" ]; then
        size=$(ls -lh "$file" | awk '{print $5}')
        echo "     • $file ($size)"
    else
        echo -e "${YELLOW}     ⚠ $file (NO ENCONTRADO - opcional)${NC}"
    fi
done

# Verificar tamaño del paquete
PACKAGE_SIZE=$(ls -lh lambda_function.zip | awk '{print $5}')
echo ""
echo -e "${GREEN}   ✓ Paquete creado: lambda_function.zip ($PACKAGE_SIZE)${NC}"
echo ""

# ═══════════════════════════════════════════════════════════════════════
# 3. VERIFICAR QUE LA FUNCIÓN LAMBDA EXISTE
# ═══════════════════════════════════════════════════════════════════════

echo -e "${YELLOW}🔍 Verificando función Lambda...${NC}"

if aws lambda get-function --function-name $LAMBDA_FUNCTION_NAME --region $REGION &>/dev/null; then
    echo -e "${GREEN}   ✓ Función Lambda existe${NC}"
    UPDATE_MODE=true
else
    echo -e "${YELLOW}   ⚠️  Función Lambda NO existe, se creará${NC}"
    UPDATE_MODE=false
fi
echo ""

# ═══════════════════════════════════════════════════════════════════════
# 4. SUBIR CÓDIGO A LAMBDA
# ═══════════════════════════════════════════════════════════════════════

if [ "$UPDATE_MODE" = true ]; then
    echo -e "${YELLOW}📤 Actualizando código Lambda...${NC}"
    
    aws lambda update-function-code \
        --function-name $LAMBDA_FUNCTION_NAME \
        --zip-file fileb://lambda_function.zip \
        --region $REGION \
        --no-cli-pager > /dev/null
    
    echo -e "${GREEN}   ✓ Código actualizado${NC}"
else
    echo -e "${YELLOW}📤 Creando función Lambda...${NC}"
    
    # Nota: Esto requiere un ROLE ARN configurado
    echo -e "${RED}   ⚠️  Debes crear la función manualmente o configurar ROLE_ARN${NC}"
    echo "   Usar AWS Console o:"
    echo "   aws lambda create-function --function-name $LAMBDA_FUNCTION_NAME ..."
    exit 1
fi
echo ""

# ═══════════════════════════════════════════════════════════════════════
# 5. ACTUALIZAR CONFIGURACIÓN DEL LAYER
# ═══════════════════════════════════════════════════════════════════════

echo -e "${YELLOW}🔧 Actualizando configuración...${NC}"

aws lambda update-function-configuration \
    --function-name $LAMBDA_FUNCTION_NAME \
    --layers "$LAYER_ARN" \
    --timeout 300 \
    --memory-size 512 \
    --region $REGION \
    --no-cli-pager > /dev/null

echo -e "${GREEN}   ✓ Layer actualizado: $LAYER_ARN${NC}"
echo -e "${GREEN}   ✓ Timeout: 300 segundos${NC}"
echo -e "${GREEN}   ✓ Memory: 512 MB${NC}"
echo ""

# ═══════════════════════════════════════════════════════════════════════
# 6. ESPERAR A QUE LAMBDA ESTÉ LISTA
# ═══════════════════════════════════════════════════════════════════════

echo -e "${YELLOW}⏳ Esperando que Lambda esté lista...${NC}"

for i in {1..30}; do
    STATE=$(aws lambda get-function --function-name $LAMBDA_FUNCTION_NAME --region $REGION --query 'Configuration.State' --output text 2>/dev/null || echo "Unknown")
    
    if [ "$STATE" = "Active" ]; then
        echo -e "${GREEN}   ✓ Lambda está activa${NC}"
        break
    fi
    
    echo "   Estado: $STATE (esperando... $i/30)"
    sleep 2
done

if [ "$STATE" != "Active" ]; then
    echo -e "${RED}   ⚠️  Lambda no está activa después de 60s${NC}"
    echo "   Estado actual: $STATE"
fi
echo ""

# ═══════════════════════════════════════════════════════════════════════
# 7. OBTENER INFORMACIÓN DE LA FUNCIÓN
# ═══════════════════════════════════════════════════════════════════════

echo -e "${YELLOW}📊 Información de la función:${NC}"

FUNCTION_INFO=$(aws lambda get-function --function-name $LAMBDA_FUNCTION_NAME --region $REGION --no-cli-pager 2>/dev/null)

FUNCTION_ARN=$(echo "$FUNCTION_INFO" | grep -o '"FunctionArn": "[^"]*"' | cut -d'"' -f4)
FUNCTION_URL=$(echo "$FUNCTION_INFO" | grep -o '"FunctionUrl": "[^"]*"' | cut -d'"' -f4 || echo "No configurada")
LAST_MODIFIED=$(echo "$FUNCTION_INFO" | grep -o '"LastModified": "[^"]*"' | cut -d'"' -f4)
CODE_SIZE=$(echo "$FUNCTION_INFO" | grep -o '"CodeSize": [0-9]*' | cut -d' ' -f2)

echo "   ARN: $FUNCTION_ARN"
echo "   URL: $FUNCTION_URL"
echo "   Last Modified: $LAST_MODIFIED"
echo "   Code Size: $(numfmt --to=iec-i --suffix=B $CODE_SIZE 2>/dev/null || echo ${CODE_SIZE}B)"
echo ""

# ═══════════════════════════════════════════════════════════════════════
# 8. TEST RÁPIDO
# ═══════════════════════════════════════════════════════════════════════

echo -e "${YELLOW}🧪 Test rápido (opcional)...${NC}"
read -p "¿Ejecutar test? (y/N): " -n 1 -r
echo ""

if [[ $REPLY =~ ^[Yy]$ ]]; then
    echo -e "${BLUE}   Invocando Lambda...${NC}"
    
    TEST_PAYLOAD='{"function": "detectar_correos_s3", "params": {"max_results": 1}}'
    
    aws lambda invoke \
        --function-name $LAMBDA_FUNCTION_NAME \
        --payload "$TEST_PAYLOAD" \
        --region $REGION \
        response.json \
        --no-cli-pager > /dev/null
    
    echo ""
    echo -e "${BLUE}   Respuesta:${NC}"
    cat response.json | jq '.' 2>/dev/null || cat response.json
    echo ""
    rm -f response.json
else
    echo -e "${YELLOW}   Test omitido${NC}"
fi
echo ""

# ═══════════════════════════════════════════════════════════════════════
# 9. RESUMEN FINAL
# ═══════════════════════════════════════════════════════════════════════

echo ""
echo "═══════════════════════════════════════════════════════════════════════"
echo -e "           ${GREEN}✅ DEPLOYMENT COMPLETADO${NC}"
echo "═══════════════════════════════════════════════════════════════════════"
echo ""
echo -e "${BLUE}📋 Funciones disponibles:${NC}"
echo "   ⭐ detectar_correos_s3"
echo "   ⭐ obtener_historial_thread_s3"
echo "   ✅ enviar_email_aws"
echo "   📧 get_thread_gmail, send_email, send_bulk_emails"
echo "   🤖 request_elevenLabs, demo_ventas"
echo ""
echo -e "${BLUE}🔗 Endpoint:${NC}"
if [ "$FUNCTION_URL" != "No configurada" ]; then
    echo "   $FUNCTION_URL"
else
    echo "   Usar AWS Console para configurar Function URL"
fi
echo ""
echo -e "${GREEN}✅ Listo para usar en producción${NC}"
echo ""
echo "═══════════════════════════════════════════════════════════════════════"
