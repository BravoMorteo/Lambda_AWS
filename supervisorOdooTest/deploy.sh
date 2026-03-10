#!/bin/bash
# Script de deployment para Lambda supervisorOdooTest
# Versión limpia y simplificada

set -e

LAMBDA_NAME="supervisorOdooTest"
SOURCE_DIR="/home/devsoft/Documentos/Lambdas AWS/supervisorOdooTest"
DEPLOY_DIR="/tmp/lambda_deploy_$(date +%Y%m%d_%H%M%S)"

echo "========================================="
echo "🚀 DEPLOYMENT: $LAMBDA_NAME"
echo "========================================="
echo ""

# 1. Crear directorio temporal
echo "📁 Creando directorio temporal..."
mkdir -p "$DEPLOY_DIR"
cd "$SOURCE_DIR"

# 2. Copiar archivos Python (excluyendo archivos de test)
echo "📋 Copiando archivos del Lambda..."
for f in *.py; do
    if [[ ! "$f" =~ ^test_ ]] && [[ ! "$f" =~ ^analyze_ ]]; then
        cp "$f" "$DEPLOY_DIR/"
    fi
done
echo "  ✓ Archivos Python copiados (sin test_* ni analyze_*)"

# 3. Crear ZIP (sin dependencias externas)
cd "$DEPLOY_DIR"
echo "🗜️  Creando paquete ZIP..."
ZIP_FILE="/tmp/lambda_deploy.zip"
zip -r "$ZIP_FILE" . -x "*.pyc" "*__pycache__*" "test_*" "analyze_*" -q

ZIP_SIZE=$(du -h "$ZIP_FILE" | cut -f1)
echo "  ✓ Paquete creado: $ZIP_SIZE"
echo ""

# 6. Mostrar archivos incluidos
echo "📊 Archivos principales incluidos:"
unzip -l "$ZIP_FILE" | grep "\.py$" | grep -v "dateutil" | awk '{print "  • " $4}'
echo ""

# 7. Confirmar deployment
read -p "¿Continuar con el deployment a AWS? (y/n): " -n 1 -r
echo ""

if [[ ! $REPLY =~ ^[Yy]$ ]]; then
    echo "❌ Deployment cancelado"
    rm -rf "$DEPLOY_DIR" "$ZIP_FILE"
    exit 1
fi

# 8. Actualizar Lambda en AWS
echo ""
echo "☁️  Actualizando Lambda en AWS..."
aws lambda update-function-code \
    --function-name "$LAMBDA_NAME" \
    --zip-file "fileb://$ZIP_FILE" \
    --no-cli-pager > /tmp/lambda_deploy_result.json

if [ $? -eq 0 ]; then
    echo ""
    echo "✓ Lambda actualizado exitosamente"
else
    echo ""
    echo "❌ Error al actualizar Lambda"
    cat /tmp/lambda_deploy_result.json
    exit 1
fi

# 9. Esperar a que esté listo
echo ""
echo "⏳ Esperando actualización..."
aws lambda wait function-updated --function-name "$LAMBDA_NAME"
echo "✓ Lambda listo"
echo ""

# 10. Mostrar resumen
echo "========================================="
echo "✅ DEPLOYMENT COMPLETADO"
echo "========================================="
echo ""
echo "📋 Resumen:"
echo "  • Lambda: $LAMBDA_NAME"
echo "  • Tamaño: $ZIP_SIZE"
echo ""
echo "🔗 URL Lambda:"
echo "  https://vvnhxx32snd4eiudlhozznaspy0ryskw.lambda-url.us-east-1.on.aws/"
echo ""
echo "📝 Funciones disponibles:"
echo "  • leads_information"
echo "  • leads_report"
echo "  • upload_report_to_s3"
echo "  • Y funciones de chatter (get_lead_chatter, add_lead_note, etc.)"
echo ""

# 11. Limpieza
rm -rf "$DEPLOY_DIR" "$ZIP_FILE" /tmp/lambda_deploy_result.json
echo "✓ Archivos temporales eliminados"
echo ""
