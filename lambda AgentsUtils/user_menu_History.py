#!/usr/bin/env python3
"""
User Menu History - Historial de comidas por usuario
Retorna lo que ha comido cada usuario desde el inicio de la semana hasta hoy
"""

import os
import json
import xmlrpc.client
from datetime import datetime, timedelta, timezone
from collections import defaultdict
from dateutil import parser
import odoo_connect


def get_menu_users(params=None):
    """
    Obtener el historial de comida de los usuarios desde n días hacia atrás hasta hoy

    Args:
        params (dict): {
            "dias": int - Número de días hacia atrás (default: 5)
        }

    Lógica de fechas:
    - Si dias=1: solo hoy
    - Si dias=5: últimos 5 días incluyendo hoy
    - Si dias=30: últimos 30 días incluyendo hoy    Returns:
        dict: {
            "success": True/False,
            "data": {reporte con historial de comidas},
            "error": "mensaje de error si aplica"
        }
    """
    try:
        # Obtener parámetros
        if params is None:
            params = {}

        dias_atras = params.get(
            "dias", 5
        )  # Default: 5 días        # Validar que dias sea un número positivo
        if not isinstance(dias_atras, int) or dias_atras < 1:
            return {
                "success": False,
                "error": "El parámetro 'dias' debe ser un número entero positivo",
            }

        # Definir fechas - desde n días atrás hasta hoy
        hoy = datetime.now(timezone.utc)

        # Calcular fecha de inicio (n días atrás a las 00:00:00)
        fecha_inicio = (hoy - timedelta(days=dias_atras - 1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )

        print(
            f"📅 Periodo: {fecha_inicio.strftime('%d/%m/%Y')} hasta {hoy.strftime('%d/%m/%Y %H:%M')}"
        )
        print(f"   Días incluidos: {dias_atras} días hacia atrás")

        # Conectar a Odoo
        odoo_connection = odoo_connect.setup_odoo_connection()
        db = odoo_connection["db"]
        uid = odoo_connection["uid"]
        password = odoo_connection["password"]
        models = odoo_connection["models"]

        # === Consultar órdenes de punto de venta (comidas) ===
        print("🔍 Consultando órdenes de punto de venta...")
        ordenes = models.execute_kw(
            db,
            uid,
            password,
            "pos.order",
            "search_read",
            [
                [
                    ("date_order", ">=", fecha_inicio.strftime("%Y-%m-%d %H:%M:%S")),
                    ("date_order", "<=", hoy.strftime("%Y-%m-%d %H:%M:%S")),
                    ("state", "in", ["finished"]),
                ]
            ],
            {
                "fields": [
                    "id",
                    "name",
                    "partner_id",
                    "user_id",
                    "date_order",
                    "amount_total",
                    "state",
                    "session_id",
                    "pos_reference",
                ]
            },
        )

        print(f"   ✓ {len(ordenes)} órdenes encontradas")

        if not ordenes:
            return {
                "success": True,
                "data": {
                    "titulo": "Historial de Comidas por Usuario",
                    "fecha_reporte": hoy.strftime("%d/%m/%Y %H:%M"),
                    "periodo": {
                        "desde": fecha_inicio.strftime("%d/%m/%Y"),
                        "hasta": hoy.strftime("%d/%m/%Y"),
                        "dias_incluidos": dias_atras,
                    },
                    "usuarios": [],
                    "mensaje": "No hay órdenes en el periodo seleccionado",
                },
            }

        # === Obtener líneas de orden (productos/comidas específicas) ===
        print("🔍 Consultando productos de las órdenes...")
        orden_ids = [o["id"] for o in ordenes]
        lineas = models.execute_kw(
            db,
            uid,
            password,
            "pos.order.line",
            "search_read",
            [[("order_id", "in", orden_ids)]],
            {
                "fields": [
                    "id",
                    "order_id",
                    "product_id",
                    "qty",
                    "price_unit",
                    "price_subtotal",
                    "price_subtotal_incl",
                    "full_product_name",
                ]
            },
        )

        print(f"   ✓ {len(lineas)} productos/items encontrados")

        # === Agrupar por usuario (partner_id = cliente que comió) ===
        usuarios = defaultdict(
            lambda: {
                "nombre": "",
                "email": "",
                "total_ordenes": 0,
                "total_gastado": 0,
                "productos_consumidos": [],
                "productos_unicos": set(),
                "ordenes_por_dia": defaultdict(list),
                "ordenes": [],
            }
        )

        # Mapear líneas por orden
        lineas_por_orden = defaultdict(list)
        for linea in lineas:
            orden_id = (
                linea["order_id"][0]
                if isinstance(linea["order_id"], list)
                else linea["order_id"]
            )
            lineas_por_orden[orden_id].append(linea)

        # === Procesar órdenes ===
        print("📊 Procesando órdenes por usuario...")
        for orden in ordenes:
            # Identificar usuario (cliente que comió)
            if orden.get("partner_id"):
                usuario_id = orden["partner_id"][0]
                usuario_nombre = orden["partner_id"][1]
            else:
                usuario_id = f"anonimo_{orden['id']}"
                usuario_nombre = "Cliente Anónimo"

            fecha_orden = (
                parser.parse(orden["date_order"]) if orden.get("date_order") else hoy
            )
            fecha_dia = fecha_orden.strftime("%Y-%m-%d")
            fecha_display = fecha_orden.strftime("%d/%m/%Y")
            hora_display = fecha_orden.strftime("%H:%M")
            dia_semana = fecha_orden.strftime("%A")

            monto = orden.get("amount_total", 0)

            usuarios[usuario_id]["nombre"] = usuario_nombre
            usuarios[usuario_id]["total_ordenes"] += 1
            usuarios[usuario_id]["total_gastado"] += monto

            # Productos de esta orden
            productos_orden = []
            for linea in lineas_por_orden.get(orden["id"], []):
                producto_nombre = linea.get("full_product_name") or (
                    linea["product_id"][1]
                    if linea.get("product_id")
                    else "Producto Desconocido"
                )

                producto = {
                    "nombre": producto_nombre,
                    "cantidad": linea.get("qty", 0),
                    "precio_unitario": round(linea.get("price_unit", 0), 2),
                    "subtotal": round(
                        linea.get("price_subtotal_incl")
                        or linea.get("price_subtotal", 0),
                        2,
                    ),
                }
                productos_orden.append(producto)

                usuarios[usuario_id]["productos_consumidos"].append(producto_nombre)
                usuarios[usuario_id]["productos_unicos"].add(producto_nombre)

            orden_info = {
                "id": orden["id"],
                "referencia": orden.get("pos_reference") or orden.get("name", ""),
                "fecha": fecha_display,
                "hora": hora_display,
                "dia_semana": dia_semana,
                "monto": round(monto, 2),
                "estado": orden.get("state", ""),
                "productos": productos_orden,
                "total_items": len(productos_orden),
            }

            usuarios[usuario_id]["ordenes"].append(orden_info)
            usuarios[usuario_id]["ordenes_por_dia"][fecha_dia].append(orden_info)

        # === Construir reporte ===
        print("📋 Construyendo reporte final...")

        # Generar lista de todos los días del periodo
        dias_periodo = []
        for i in range(dias_atras):
            dia = hoy - timedelta(days=dias_atras - 1 - i)
            dias_periodo.append(
                {
                    "fecha": dia.strftime("%Y-%m-%d"),
                    "fecha_display": dia.strftime("%d/%m/%Y"),
                    "dia_semana": dia.strftime("%A"),
                }
            )

        reporte = {
            "metadata": {
                "fecha_reporte": hoy.strftime("%d/%m/%Y %H:%M"),
                "periodo": {
                    "desde": fecha_inicio.strftime("%d/%m/%Y"),
                    "hasta": hoy.strftime("%d/%m/%Y"),
                    "dias_incluidos": dias_atras,
                },
                "total_usuarios": len(usuarios),
                "total_ordenes": sum(u["total_ordenes"] for u in usuarios.values()),
            },
            "usuarios": {},
        }

        # Ordenar usuarios por nombre y construir objeto con usuarios como claves
        for usuario_id, data in sorted(usuarios.items(), key=lambda x: x[1]["nombre"]):
            # Crear un mapa de órdenes por fecha
            ordenes_por_fecha = {}
            for orden in data["ordenes"]:
                fecha_orden = datetime.strptime(orden["fecha"], "%d/%m/%Y").strftime(
                    "%Y-%m-%d"
                )
                if fecha_orden not in ordenes_por_fecha:
                    ordenes_por_fecha[fecha_orden] = []
                ordenes_por_fecha[fecha_orden].append(orden)

            # Construir array de órdenes garantizando una entrada por cada día
            ordenes_completas = []
            for dia_info in dias_periodo:
                fecha_dia = dia_info["fecha"]

                if fecha_dia in ordenes_por_fecha:
                    # Si hay órdenes en este día, agregar la más reciente
                    ordenes_dia = sorted(
                        ordenes_por_fecha[fecha_dia],
                        key=lambda x: x["hora"],
                        reverse=True,
                    )
                    ordenes_completas.append(ordenes_dia[0])
                else:
                    # Si no hay orden, crear entrada vacía
                    ordenes_completas.append(
                        {
                            "id": None,
                            "referencia": "Sin orden",
                            "fecha": dia_info["fecha_display"],
                            "hora": "--:--",
                            "dia_semana": dia_info["dia_semana"],
                            "monto": 0.0,
                            "estado": "sin_datos",
                            "productos": [],
                            "total_items": 0,
                            "mensaje": "No hay registro de orden para este día",
                        }
                    )

            usuario_reporte = {
                "id": usuario_id if not str(usuario_id).startswith("anonimo") else None,
                "nombre": data["nombre"],
                "total_ordenes": data["total_ordenes"],
                "total_gastado": round(data["total_gastado"], 2),
                "ordenes": ordenes_completas,  # Array con exactamente 'dias_atras' elementos
            }

            # Usar el nombre del usuario como clave (o ID si es anónimo)
            clave_usuario = (
                data["nombre"]
                if data["nombre"] != "Cliente Anónimo"
                else f"anonimo_{usuario_id}"
            )
            reporte["usuarios"][clave_usuario] = usuario_reporte

        print(f"✅ Reporte generado: {len(reporte['usuarios'])} usuarios procesados")

        return {"mensaje": json.dumps(reporte, ensure_ascii=False)}

    except Exception as e:
        import traceback

        error_msg = f"Error obteniendo historial de comidas: {str(e)}"
        print(f"❌ {error_msg}")
        print(traceback.format_exc())

        return {
            "success": False,
            "error": error_msg,
            "traceback": traceback.format_exc(),
        }


def get_nextday_menu(params=None):
    # 1. Variables de entorno
    url = os.environ.get("ODOO_URL")
    db = os.environ.get("ODOO_DB")
    username = os.environ.get("ODOO_USER")
    password = os.environ.get("ODOO_PASSWORD")

    try:
        # 2. Autenticación con Odoo
        common = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/common")
        uid = common.authenticate(db, username, password, {})
        if not uid:
            return {
                "statusCode": 401,
                "body": json.dumps("Error de autenticación en Odoo"),
            }

        # 3. Búsqueda del menú para el "siguiente día" (saltando fin de semana)
        models = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/object")
        today = datetime.now()

        # Si hoy es viernes (4), sumar 3 días para llegar al lunes. Si no, sumar 1.
        if today.weekday() == 4:
            tomorrow = today + timedelta(days=3)
        else:
            tomorrow = today + timedelta(days=1)

        tomorrow_str = tomorrow.strftime("%Y-%m-%d")

        search_domain = [["date_from", "=", tomorrow_str]]
        product_ids = models.execute_kw(
            db, uid, password, "super.menu", "search", [search_domain]
        )

        fields_to_read = [
            "d_hard1_id",
            "d_hard2_id",
            "guarn1_id",
            "guarn2_id",
            "guarn3_id",
            "salad_id",
            "caldo_id",
            "snack_id",
            "snack2_id",
            "dessert_id",
            "fruit_id",
            "water_id",
            "salsa_id",
            "accomp1_id",
            "accomp2_id",
        ]
        menus = models.execute_kw(
            db,
            uid,
            password,
            "super.menu",
            "read",
            [product_ids],
            {"fields": fields_to_read},
        )

        # 4. Estructurar el JSON
        menu_estructurado = {
            "platos_fuertes": [],
            "guarniciones": [],
            "ensaladas_caldos": [],
            "snacks_postres_frutas": [],
            "aguas": [],
            "extras": [],
        }

        def agregar_item(categoria, campo_valor):
            if isinstance(campo_valor, list) and len(campo_valor) == 2:
                menu_estructurado[categoria].append(
                    {"id": campo_valor[0], "nombre": campo_valor[1]}
                )

        for menu in menus:
            agregar_item("platos_fuertes", menu.get("d_hard1_id"))
            agregar_item("platos_fuertes", menu.get("d_hard2_id"))

            agregar_item("guarniciones", menu.get("guarn1_id"))
            agregar_item("guarniciones", menu.get("guarn2_id"))
            agregar_item("guarniciones", menu.get("guarn3_id"))

            agregar_item("ensaladas_caldos", menu.get("salad_id"))
            agregar_item("ensaladas_caldos", menu.get("caldo_id"))

            agregar_item("snacks_postres_frutas", menu.get("snack_id"))
            agregar_item("snacks_postres_frutas", menu.get("snack2_id"))
            agregar_item("snacks_postres_frutas", menu.get("dessert_id"))
            agregar_item("snacks_postres_frutas", menu.get("fruit_id"))

            agregar_item("aguas", menu.get("water_id"))

            agregar_item("extras", menu.get("salsa_id"))
            agregar_item("extras", menu.get("accomp1_id"))
            agregar_item("extras", menu.get("accomp2_id"))

        # 5 Retornar el JSON exitoso
        return {
            "statusCode": 200,
            "body": json.dumps(menu_estructurado, ensure_ascii=False),
        }

    except Exception as e:
        # Manejo de errores básico
        print(f"Error al conectar con Odoo: {str(e)}")
        return {"statusCode": 500, "body": json.dumps({"error": str(e)})}
