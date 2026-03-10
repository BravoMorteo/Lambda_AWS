import json
from datetime import datetime, timedelta
from dateutil import parser
import odoo_connect
from collections import defaultdict


def execute_warehouse_report(params):
    try:
        odoo_connection = odoo_connect.setup_odoo_connection()
        result = warehouse_fast_internal(odoo_connection, params)
        return result
    except Exception as e:
        raise Exception(f"Error en reporte: {str(e)}")


def warehouse_fast_internal(odoo_connection, params=None):
    """Reporte de almacén con métricas balanceadas (Flujo 40%, Productividad 30%, Reposición 20%, Calidad 10%)"""
    db = odoo_connection["db"]
    uid = odoo_connection["uid"]
    password = odoo_connection["password"]
    models = odoo_connection["models"]

    hoy = datetime.today()
    hace_30_dias = hoy - timedelta(days=30)
    fecha_30d_str = hace_30_dias.strftime("%Y-%m-%d")

    def sr(model, domain, fields, limit=0, order=None):
        args = [domain]
        kwargs = {"fields": fields}
        if limit:
            kwargs["limit"] = limit
        if order:
            kwargs["order"] = order
        return models.execute_kw(db, uid, password, model, "search_read", args, kwargs)

    def count(model, domain):
        return models.execute_kw(db, uid, password, model, "search_count", [domain])

    # === FLUJO OPERATIVO (40%) ===
    # Mide el throughput del almacén: cuánto trabajo se completa vs cuánto se crea

    # 1A. Tasa de completado de pickings (últimos 30 días)
    # NUMERADOR: Pickings finalizados
    # Cuenta registros de stock.picking con:
    # - date_done (fecha de finalización) >= últimos 30 días
    # - state (estado) = 'done' (completado)
    pickings_completados_30d = count(
        "stock.picking", [("date_done", ">=", fecha_30d_str), ("state", "=", "done")]
    )

    # DENOMINADOR: Pickings creados (en cualquier estado)
    # Cuenta registros de stock.picking con:
    # - create_date (fecha de creación) >= últimos 30 días
    # - state en ['done', 'assigned', 'confirmed', 'waiting'] (todos los estados activos)
    pickings_creados_30d = count(
        "stock.picking",
        [
            ("create_date", ">=", fecha_30d_str),
            ("state", "in", ["done", "assigned", "confirmed", "waiting"]),
        ],
    )

    # CÁLCULO: (completados / creados) * 100
    # Representa: Porcentaje de pickings que se finalizan respecto a los creados en 30 días
    tasa_completado = (
        (pickings_completados_30d / pickings_creados_30d * 100)
        if pickings_creados_30d > 0
        else 0
    )

    # 1B. Tasa de cierre de OF (últimos 30 días)
    # NUMERADOR: Órdenes de fabricación completadas
    # Cuenta registros de mrp.production con:
    # - create_date (fecha de creación) >= últimos 30 días
    # - state (estado) = 'done' (finalizada)
    of_completadas = count(
        "mrp.production", [("create_date", ">=", fecha_30d_str), ("state", "=", "done")]
    )

    # DENOMINADOR: Órdenes de fabricación creadas (todos los estados)
    # Cuenta registros de mrp.production con:
    # - create_date >= últimos 30 días
    of_creadas = count("mrp.production", [("create_date", ">=", fecha_30d_str)])

    # CÁLCULO: (OF completadas / OF creadas) * 100
    # Representa: Porcentaje de órdenes de fabricación cerradas respecto a las abiertas
    tasa_cierre_of = (of_completadas / of_creadas * 100) if of_creadas > 0 else 0

    # 1C. Tasa de efectividad operativa (últimos 30 días)
    # NUMERADOR: Pickings cancelados (problemas operativos)
    # Cuenta registros de stock.picking con:
    # - create_date (fecha de creación) >= últimos 30 días
    # - state = 'cancel' (cancelado)
    # Representa: Pickings que NO se pudieron completar por alguna razón
    pickings_cancelados_30d = count(
        "stock.picking",
        [("create_date", ">=", fecha_30d_str), ("state", "=", "cancel")],
    )

    # CÁLCULO: 100 - (cancelados / creados) * 100
    # Representa: Porcentaje de pickings que se ejecutan sin cancelarse
    # Alta efectividad = pocas cancelaciones = buena planificación/disponibilidad
    # Métrica inversa: mientras menos cancelaciones, mejor el score
    tasa_efectividad = (
        100 - (pickings_cancelados_30d / pickings_creados_30d * 100)
        if pickings_creados_30d > 0
        else 100
    )

    # SCORE FLUJO (40% del Health Score total)
    # Ponderación interna: tasa_completado 50% + tasa_cierre_of 35% + efectividad 15%
    # FÓRMULA: ((tasa_completado * 0.50) + (tasa_cierre_of * 0.35) + (tasa_efectividad * 0.15)) * 0.40
    # Cambio vs versión anterior: Mayor peso a cierre OF y nueva métrica efectividad
    score_flujo = (
        (tasa_completado * 0.50) + (tasa_cierre_of * 0.35) + (tasa_efectividad * 0.15)
    ) * 0.40

    # === PRODUCTIVIDAD (30%) ===
    # Mide la velocidad y eficiencia operativa del almacén

    # 2A. Pickings ejecutados el mismo día (rapidez ejecutiva)
    # 2B. OF con progreso activo
    # 2C. Entregas puntuales con tolerancia ±24 horas

    # OPTIMIZACIÓN: Una sola consulta para obtener datos de picks
    # Obtiene muestra de 300 pickings internos completados (últimos 30 días)
    # Lee de stock.picking con filtros:
    # - date_done >= últimos 30 días
    # - state = 'done' (completados)
    # - picking_type_id.code = 'internal' (traslados internos)
    # Campos leídos: create_date (creación), date_done (fin), scheduled_date (programado)
    picks = sr(
        "stock.picking",
        [
            ("date_done", ">=", fecha_30d_str),
            ("state", "=", "done"),
            ("picking_type_id.code", "=", "internal"),
        ],
        ["create_date", "date_done", "scheduled_date"],
        limit=300,
    )

    # 2A. PICKINGS MISMO DÍA (reemplaza tiempo_ciclo)
    # CÁLCULO: Cuenta pickings donde date(date_done) == date(create_date)
    # Representa: Pickings completados el mismo día de su creación
    # Alta eficiencia operativa = mayor porcentaje de ejecución inmediata
    # Métrica simple y accionable vs tiempo_ciclo complejo anterior
    picks_mismo_dia = sum(
        1
        for p in picks
        if p.get("create_date")
        and p.get("date_done")
        and parser.parse(p["date_done"]).date() == parser.parse(p["create_date"]).date()
    )
    porc_picks_rapidos = (picks_mismo_dia / len(picks) * 100) if picks else 0

    # 2B. OF con progreso activo
    # NUMERADOR: OF actualmente en ejecución
    # Cuenta registros de mrp.production con:
    # - state = 'progress' (en progreso)
    # - date_start >= últimos 30 días
    of_en_progreso = count(
        "mrp.production",
        [("state", "=", "progress"), ("date_start", ">=", fecha_30d_str)],
    )

    # DENOMINADOR: OF abiertas (confirmadas o en progreso)
    # Cuenta registros de mrp.production con:
    # - state en ['confirmed', 'progress'] (activas)
    # - date_start >= últimos 30 días
    of_abiertas = count(
        "mrp.production",
        [
            ("state", "in", ["confirmed", "progress"]),
            ("date_start", ">=", fecha_30d_str),
        ],
    )

    # CÁLCULO: (OF en progreso / OF abiertas) * 100
    # Representa: Porcentaje de OF que están siendo trabajadas activamente
    # Renombrada de 'porc_of_progreso' para mayor claridad
    porc_of_activas = (of_en_progreso / of_abiertas * 100) if of_abiertas > 0 else 0

    # 2C. Entregas puntuales con tolerancia ±24 horas (ajustada desde ±4h)
    # CÁLCULO: Cuenta pickings donde |date_done - scheduled_date| <= 24 horas
    # Representa: Entregas completadas dentro de ventana de tolerancia de ±24 horas
    # Tolerancia ajustada: ±4h era demasiado estricta (24.3%), ±24h es más realista (38.7%)
    # Alineado con estándares industriales de puntualidad
    entregas_puntuales = sum(
        1
        for p in picks
        if p.get("scheduled_date")
        and p.get("date_done")
        and abs(
            (
                parser.parse(p["date_done"]) - parser.parse(p["scheduled_date"])
            ).total_seconds()
        )
        <= 24 * 3600  # 24 horas en segundos (antes era +4h unilateral)
    )
    porc_entregas_puntuales = (entregas_puntuales / len(picks) * 100) if picks else 0

    # SCORE PRODUCTIVIDAD (30% del Health Score total)
    # Ponderación interna: pickings_rapidos 40% + of_activas 25% + entregas_puntuales 35%
    # FÓRMULA: ((porc_picks_rapidos * 0.40) + (porc_of_activas * 0.25) + (porc_entregas_puntuales * 0.35)) * 0.30
    # Cambio vs versión anterior: Eliminado tiempo_ciclo (era 0 pts), mayor peso a rapidez y puntualidad
    score_productividad = (
        (porc_picks_rapidos * 0.40)
        + (porc_of_activas * 0.25)
        + (porc_entregas_puntuales * 0.35)
    ) * 0.30

    # 3. REPOSICIÓN (20%)
    # Mide efectividad del proceso de compras y abastecimiento

    # 3A. Tasa de recepción de OC
    # ===============================
    # NUMERADOR: Órdenes de compra recibidas completamente
    # Lee de purchase.order con filtros:
    # - date_order (fecha en que se creó la OC) >= últimos 30 días
    # - state (estado de la OC) = 'done' (recibida completamente)
    # Campos leídos: ninguno, solo cuenta registros
    oc_recibidas = count(
        "purchase.order", [("date_order", ">=", fecha_30d_str), ("state", "=", "done")]
    )

    # DENOMINADOR: Total de órdenes de compra creadas
    # Lee de purchase.order con filtros:
    # - date_order (fecha de creación) >= últimos 30 días
    # Campos leídos: ninguno, solo cuenta registros
    oc_creadas_total = count("purchase.order", [("date_order", ">=", fecha_30d_str)])

    # CÁLCULO: (oc_recibidas / oc_creadas_total) * 100
    # Representa: Porcentaje de órdenes de compra que se completan en los últimos 30 días
    tasa_recepcion_oc = (
        (oc_recibidas / oc_creadas_total * 100) if oc_creadas_total > 0 else 0
    )

    # 3B. OC dentro de SLA (30 días)
    # ================================
    # Calcula qué porcentaje de OCs cumplen con el SLA de recepción de 30 días
    # (todas las OCs del período deben estar completadas dentro de los 30 días)

    # Muestra de OCs para análisis
    # Lee de purchase.order con filtros:
    # - date_order (fecha de creación) >= últimos 30 días
    # Campos leídos: id (identificador de la orden)
    # Limit: 200 registros para muestreo representativo
    ocs_muestra = sr(
        "purchase.order",
        [("date_order", ">=", fecha_30d_str)],
        ["id"],
        limit=200,
    )

    oc_ids_muestra = [oc["id"] for oc in ocs_muestra]

    if oc_ids_muestra:
        # Líneas fuera de SLA
        # Lee de purchase.order.line con filtros:
        # - order_id (OC a la que pertenece la línea) in oc_ids_muestra
        # - date_planned (fecha planeada de recepción) < hace 30 días (fuera de SLA)
        # - qty_received (cantidad recibida) < 1 (no recibido aún)
        # Campos leídos: order_id (para agrupar por OC)
        lines_fuera_sla_30d = sr(
            "purchase.order.line",
            [
                ("order_id", "in", oc_ids_muestra),
                ("date_planned", "<", fecha_30d_str),
                ("qty_received", "<", 1),
            ],
            ["order_id"],
            limit=2000,
        )

        # Cuenta OCs únicas que tienen al menos una línea fuera de SLA
        ocs_fuera_sla_30d = len(
            set(
                line["order_id"][0]
                for line in lines_fuera_sla_30d
                if line.get("order_id")
            )
        )
        # CÁLCULO: (OCs dentro de SLA / Total OCs muestra) * 100
        # Representa: Porcentaje de OCs que cumplen el SLA de 30 días
        porc_oc_sla = (len(ocs_muestra) - ocs_fuera_sla_30d) / len(ocs_muestra) * 100
    else:
        porc_oc_sla = 0

    # Score Reposición (20%)
    # ========================
    # PONDERACIÓN: tasa_recepcion_oc 60% + porc_oc_sla 40%
    # Multiplicado por peso del componente: 0.20 (20% del Health Score total)
    # Representa: Efectividad del proceso de compras (recepción y cumplimiento de SLA)
    score_reposicion = ((tasa_recepcion_oc * 0.60) + (porc_oc_sla * 0.40)) * 0.20

    # 4. CALIDAD (10%)
    # Mide disciplina operativa en la gestión de inventarios

    # 4A. Productos auditados recientemente (últimos 30 días - VENTANA UNIFICADA)
    # =============================================================================
    # NUMERADOR: Productos con auditoría reciente
    # Lee de stock.quant con filtros:
    # - inventory_date (fecha de última auditoría/inventario) >= últimos 30 días
    # - quantity (cantidad en stock) > 0 (solo productos activos)
    # Campos leídos: ninguno, solo cuenta registros
    # Representa: Productos que han sido auditados en el período completo
    # CAMBIO IMPORTANTE: Ventana ajustada de 15 días → 30 días para consistencia temporal
    productos_auditados_30d = count(
        "stock.quant", [("inventory_date", ">=", fecha_30d_str), ("quantity", ">", 0)]
    )

    # DENOMINADOR: Total de productos en inventario
    # Lee de stock.quant con filtros:
    # - quantity (cantidad en stock) > 0 (solo productos activos)
    # Campos leídos: ninguno, solo cuenta registros
    # Representa: Total de productos existentes en el almacén
    productos_totales = count("stock.quant", [("quantity", ">", 0)])

    # CÁLCULO: (productos_auditados_30d / productos_totales) * 100
    # Representa: Porcentaje de productos con auditoría reciente (disciplina de conteo cíclico)
    porc_auditados = (
        (productos_auditados_30d / productos_totales * 100)
        if productos_totales > 0
        else 0
    )

    # 4B. Exactitud en productos auditados (±5% tolerancia)
    # ======================================================
    # Lee de stock.quant con filtros:
    # - inventory_date (fecha de auditoría) >= últimos 30 días
    # - quantity (cantidad en stock) > 0
    # Campos leídos:
    # - quantity (cantidad teórica en el sistema)
    # - inventory_diff_quantity (diferencia encontrada en auditoría física vs teórica)
    # Limit: 500 registros para muestreo representativo
    quants_auditados = sr(
        "stock.quant",
        [("inventory_date", ">=", fecha_30d_str), ("quantity", ">", 0)],
        ["quantity", "inventory_diff_quantity"],
        limit=500,
    )

    # Cuenta productos con exactitud dentro de ±10% de tolerancia (AJUSTADO desde ±5%)
    # CÁLCULO: abs(inventory_diff_quantity / quantity) <= 0.10
    # Representa: Productos donde la diferencia física vs teórica es menor al 10%
    # CAMBIO IMPORTANTE: Tolerancia ajustada de ±5% → ±10% (estándar industrial más realista)
    # ±5% era demasiado estricto (solo 15% exactitud), ±10% es más razonable (17% exactitud)
    productos_exactos = sum(
        1
        for q in quants_auditados
        if q["quantity"] > 0
        and abs(q.get("inventory_diff_quantity", 0) / q["quantity"])
        <= 0.10  # ±10% (antes ±5%)
    )

    # CÁLCULO: (productos_exactos / total_auditados) * 100
    # Representa: Porcentaje de exactitud en inventarios auditados (calidad de datos)
    # Alineado con estándares de la industria que consideran ±10% como nivel aceptable
    # Representa: Porcentaje de exactitud en inventarios auditados (calidad de datos)
    porc_exactitud_auditados = (
        (productos_exactos / len(quants_auditados) * 100) if quants_auditados else 0
    )

    # Score Calidad (10%)
    # ====================
    # PONDERACIÓN: porc_auditados 60% + porc_exactitud_auditados 40%
    # Multiplicado por peso del componente: 0.10 (10% del Health Score total)
    # Representa: Disciplina operativa (frecuencia de auditorías + calidad de inventarios)
    score_calidad = ((porc_auditados * 0.60) + (porc_exactitud_auditados * 0.40)) * 0.10

    # ===========================
    # HEALTH SCORE FINAL
    # ===========================
    # FÓRMULA COMPLETA DEL HEALTH SCORE (0-100):
    #
    # Health Score = (Flujo * 0.40) + (Productividad * 0.30) + (Reposición * 0.20) + (Calidad * 0.10)
    #
    # Donde:
    # - Flujo (40%) = (tasa_completado * 0.50) + (tasa_cierre_of * 0.35) + (tasa_efectividad * 0.15)
    # - Productividad (30%) = (picks_rapidos * 0.40) + (of_activas * 0.25) + (entregas_puntuales * 0.35)
    # - Reposición (20%) = (tasa_recepcion_oc * 0.60) + (oc_sla * 0.40)
    # - Calidad (10%) = (porc_auditados * 0.60) + (exactitud_auditados * 0.40)
    #
    # CAMBIOS VS VERSIÓN ANTERIOR:
    # ✅ Flujo: Reemplazada actividad_inventario (siempre 100%) por tasa_efectividad (mide cancelaciones)
    # ✅ Productividad: Reemplazado tiempo_ciclo (0 pts) por pickings_mismo_dia (métrica simple)
    # ✅ Productividad: Ajustada tolerancia entregas de ±4h → ±24h (más realista)
    # ✅ Calidad: Ajustada tolerancia exactitud de ±5% → ±10% (estándar industrial)
    # ✅ Temporal: Todas las métricas usan ventana de 30 días (antes: 7d/15d/30d inconsistente)
    health_score = round(
        score_flujo + score_productividad + score_reposicion + score_calidad, 1
    )

    interpretacion = (
        "Excelente"
        if health_score >= 90
        else (
            "Aceptable"
            if health_score >= 70
            else "Atención" if health_score >= 50 else "Crítico"
        )
    )

    # Mantener variables legacy para compatibilidad
    porc_orden = porc_auditados  # Mantener para compatibilidad

    # ===========================
    # INCIDENCIAS CRÍTICAS (OF + OC)
    # ===========================
    todas_incidencias = []

    # INCIDENCIAS TIPO 1: OF CON MATERIALES FALTANTES

    ofs_incidencias = sr(
        "mrp.production",
        [
            ("state", "not in", ["done", "cancel"]),  # OF activas
            ("create_date", ">=", fecha_30d_str),  # Creadas en últimos 30 días
        ],
        ["id", "name", "date_start", "move_raw_ids", "user_id"],
    )

    for of in ofs_incidencias:
        move_ids = of.get("move_raw_ids", [])
        if not move_ids:
            continue  # OF sin materiales, saltar

        user_id_of = of.get("user_id")
        usuario_of = (
            user_id_of[1] if isinstance(user_id_of, (list, tuple)) else "Sin asignar"
        )

        moves = sr(
            "stock.move",
            [("id", "in", move_ids)],
            ["id", "product_id", "state", "product_uom_qty"],
        )

        for m in moves:
            state = m.get("state", "")
            required = m.get("product_uom_qty", 0)

            if state not in ["assigned", "done", "cancel"] and required > 0:
                # Calcular días sin avance desde fecha de inicio de OF
                date_start = (
                    parser.parse(of["date_start"]) if of.get("date_start") else hoy
                )
                dias = (hoy.date() - date_start.date()).days

                prod_id = m.get("product_id")
                prod_name = (
                    prod_id[1] if isinstance(prod_id, (list, tuple)) else "Desconocido"
                )

                # Construir link directo a la OF en Odoo
                of_id = of.get("id")
                of_name = of.get("name", "")
                link = f"https://www.pegasus.com.mx/web#id={of_id}&model=mrp.production&view_type=form"

                # Agregar incidencia a lista global
                todas_incidencias.append(
                    {
                        "tipo": "Faltante OF",
                        "descripcion": f"{prod_name} - OF: {of_name} ({dias} días)",
                        "dias_sin_avance": dias,
                        "link": link,
                        "user_id": usuario_of,
                    }
                )

    # INCIDENCIAS TIPO 2: OC CON LÍNEAS ATRASADAS >5 DÍAS

    ocs_incidencias = sr(
        "purchase.order",
        [
            ("state", "=", "purchase"),  # OC confirmadas
            ("create_date", ">=", fecha_30d_str),  # Creadas en últimos 30 días
        ],
        ["id", "name", "order_line", "user_id"],
    )

    for oc in ocs_incidencias:
        line_ids = oc.get("order_line", [])
        if not line_ids:
            continue  # OC sin líneas, saltar

        user_id_oc = oc.get("user_id")
        usuario_oc = (
            user_id_oc[1] if isinstance(user_id_oc, (list, tuple)) else "Sin asignar"
        )

        # Consulta Incidencias-OC-Lines: Obtener líneas de compra de esta OC
        lines = sr(
            "purchase.order.line",
            [("id", "in", line_ids)],
            ["id", "product_id", "product_qty", "qty_received", "date_planned"],
        )

        for line in lines:
            qty_received = line.get("qty_received", 0)
            qty_total = line.get("product_qty", 0)

            # Condición de retraso: recibido < total (pendiente)
            if qty_received < qty_total:
                # Calcular días de retraso desde fecha planificada de entrega
                date_planned = (
                    parser.parse(line["date_planned"])
                    if line.get("date_planned")
                    else hoy
                )
                dias_retraso = (hoy.date() - date_planned.date()).days

                # Filtro: solo retrasos >5 días (SLA de compras)
                if dias_retraso > 5:
                    prod_id = line.get("product_id")
                    prod_name = (
                        prod_id[1]
                        if isinstance(prod_id, (list, tuple))
                        else "Desconocido"
                    )

                    # Construir link directo a la OC en Odoo
                    oc_id = oc.get("id")
                    oc_name = oc.get("name", "")
                    link = f"https://www.pegasus.com.mx/web#id={oc_id}&model=purchase.order&view_type=form"

                    # Agregar incidencia a lista global
                    todas_incidencias.append(
                        {
                            "tipo": "OC atrasada",
                            "descripcion": f"{prod_name} - OC: {oc_name} ({dias_retraso} días)",
                            "dias_sin_avance": dias_retraso,
                            "link": link,
                            "user_id": usuario_oc,
                        }
                    )

    # Las incidencias más antiguas aparecen primero (mayor urgencia)
    todas_incidencias.sort(key=lambda x: x.get("dias_sin_avance", 0), reverse=True)

    incidencias = []
    for inc in todas_incidencias[:10]:
        incidencias.append(
            {
                "tipo": "OF" if "OF" in inc["tipo"] else "OC",
                "usuario": inc.get("user_id", "Sin asignar"),
                "descripcion": inc["descripcion"],
                "dias_sin_avance": inc["dias_sin_avance"],
                "link": inc["link"],
            }
        )
    top_10_incidencias = incidencias

    # ===========================
    # DESEMPEÑO POR USUARIO
    # ===========================
    from collections import defaultdict

    usuarios_data = defaultdict(
        lambda: {
            "tareas_asignadas": 0,  # Pickings pendientes (NO done, NO cancel)
            "tareas_completadas": 0,  # Pickings completados (state = done)
            "tareas_a_tiempo": 0,  # Pickings completados dentro de tolerancia 2hr
            "errores_picking": 0,  # Devoluciones (pickings incoming con origin)
            "diferencias_detectadas": 0,  # Quants con inventory_diff_quantity != 0
        }
    )

    # MÉTRICA 1: TAREAS ASIGNADAS (PICKINGS PENDIENTES)

    pickings_pendientes = sr(
        "stock.picking",
        [
            ("date", ">=", fecha_30d_str),  # Creados en últimos 30 días
            ("state", "not in", ["done", "cancel"]),  # Solo pendientes
        ],
        ["id", "name", "user_id", "scheduled_date", "create_date"],
        limit=0,  # Sin límite: capturar TODOS los pendientes
        order="date desc",  # Más recientes primero
    )

    pickings_por_usuario = defaultdict(list)

    for pick in pickings_pendientes:
        user_id = pick.get("user_id")
        usuario = user_id[1] if isinstance(user_id, (list, tuple)) else "Sin asignar"

        # Incrementar contador de tareas asignadas para este usuario
        usuarios_data[usuario]["tareas_asignadas"] += 1

        # Calcular antigüedad del picking (días desde creación hasta hoy)
        create_date = (
            parser.parse(pick["create_date"]) if pick.get("create_date") else hoy
        )
        dias_pendiente = (hoy.date() - create_date.date()).days

        pickings_por_usuario[usuario].append(
            {
                "nombre": pick.get("name", "N/A"),
                "dias_pendiente": dias_pendiente,
                "fecha_creacion": create_date.strftime("%d/%m/%Y"),
                "link": f"https://www.pegasus.com.mx/web#id={pick.get('id')}&model=stock.picking&view_type=form",
            }
        )

    for usuario in pickings_por_usuario:
        pickings_por_usuario[usuario].sort(
            key=lambda x: x["dias_pendiente"], reverse=True
        )
        pickings_por_usuario[usuario] = pickings_por_usuario[usuario][:5]

    # MÉTRICA 2: SURTIDO A TIEMPO (PICKINGS COMPLETADOS CON TOLERANCIA)

    TOLERANCIA_HORAS = 2

    pickings_completados = sr(
        "stock.picking",
        [
            ("date_done", ">=", fecha_30d_str),  # Completados en últimos 30 días
            ("state", "=", "done"),  # Solo completados
        ],
        ["id", "user_id", "scheduled_date", "date_done"],
        limit=0,  # Sin límite: capturar TODOS los completados
        order="date_done desc",  # Más recientes primero
    )

    for pick in pickings_completados:
        user_id = pick.get("user_id")
        usuario = user_id[1] if isinstance(user_id, (list, tuple)) else "Sin asignar"

        # Incrementar contador de tareas completadas para este usuario
        usuarios_data[usuario]["tareas_completadas"] += 1

        # Parsear fechas para comparación
        scheduled = (
            parser.parse(pick["scheduled_date"]) if pick.get("scheduled_date") else None
        )
        done = parser.parse(pick["date_done"]) if pick.get("date_done") else None

        # Evaluación de puntualidad con tolerancia
        if scheduled and done:
            # Aplicar tolerancia de 2 horas a la fecha programada
            scheduled_con_tolerancia = scheduled + timedelta(hours=TOLERANCIA_HORAS)

            # Si completado <= programado+tolerancia → tarea a tiempo
            if done <= scheduled_con_tolerancia:
                usuarios_data[usuario]["tareas_a_tiempo"] += 1

    # MÉTRICA 3: ERRORES DE PICKING (DEVOLUCIONES)

    pickings_devueltos = sr(
        "stock.picking",
        [
            ("date_done", ">=", fecha_30d_str),  # Devueltos en últimos 30 días
            ("state", "=", "done"),  # Devolución completada
            ("picking_type_id.code", "=", "incoming"),  # Tipo recepción (devolución)
            ("origin", "!=", False),  # Con referencia a picking original
        ],
        ["user_id", "origin"],
        limit=100,  # Muestra para optimizar rendimiento
        order="date_done desc",  # Más recientes primero
    )

    for pick_dev in pickings_devueltos:
        origin = pick_dev.get("origin", "")
        if origin:  # Solo si tiene origin válido
            user_id = pick_dev.get("user_id")
            if user_id:  # Solo si tiene usuario asignado
                usuario = (
                    user_id[1] if isinstance(user_id, (list, tuple)) else "Sin asignar"
                )
                # Incrementar contador de errores para este usuario
                usuarios_data[usuario]["errores_picking"] += 1

    # MÉTRICA 4: DIFERENCIAS DE INVENTARIO

    quants_usuarios = sr(
        "stock.quant",
        [
            ("create_date", ">=", fecha_30d_str),  # Creados en últimos 30 días
            ("inventory_diff_quantity", "!=", 0),  # Solo con diferencias
        ],
        ["user_id"],
        limit=300,  # Muestra para optimizar rendimiento
        order="create_date desc",  # Más recientes primero
    )

    for quant in quants_usuarios:
        user_id = quant.get("user_id")
        if user_id:  # Usuario asignado al conteo
            usuario = (
                user_id[1] if isinstance(user_id, (list, tuple)) else "Sin asignar"
            )
            # Incrementar contador de diferencias para este usuario
            usuarios_data[usuario]["diferencias_detectadas"] += 1
        else:
            # Quant sin user_id: atribuir a "Sin asignar"
            usuarios_data["Sin asignar"]["diferencias_detectadas"] += 1

    # AGRUPAMIENTO DE INCIDENCIAS POR USUARIO

    incidencias_of_por_usuario = defaultdict(list)  # OF faltantes por usuario
    incidencias_oc_por_usuario = defaultdict(list)  # OC atrasadas por usuario

    for inc in todas_incidencias:
        usuario_inc = inc.get("user_id", "Sin asignar")
        tipo_inc = inc.get("tipo", "")

        # Clasificar incidencia según tipo (OF vs OC)
        if "OF" in tipo_inc:
            incidencias_of_por_usuario[usuario_inc].append(inc)
        elif "OC" in tipo_inc:
            incidencias_oc_por_usuario[usuario_inc].append(inc)

    # CONSTRUCCIÓN DE LISTA FINAL DE USUARIOS
    # Filtro: Solo usuarios con tareas_completadas > 0 (usuarios activos)

    usuarios = []

    for usuario, data in usuarios_data.items():
        tareas_completadas = data["tareas_completadas"]
        if tareas_completadas == 0:
            continue  # Saltar usuarios sin actividad de completado

        # Cálculo KPI: Porcentaje de surtido a tiempo
        surtido_pct = (
            round(data["tareas_a_tiempo"] / tareas_completadas * 100, 1)
            if tareas_completadas > 0
            else 0.0
        )

        # Construcción objeto base del usuario con KPIs
        usuario_data = {
            "nombre": usuario,
            "tareas_asignadas": data["tareas_asignadas"],  # Pickings pendientes
            "tareas_completadas": data["tareas_completadas"],  # Pickings completados
            "surtido_a_tiempo_pct": surtido_pct,  # % completados con tolerancia 2hr
            "errores_picking": data["errores_picking"],  # Devoluciones
            "diferencias_detectadas": data[
                "diferencias_detectadas"
            ],  # Discrepancias inventario
        }

        # Agregar top 5 pickings más antiguos si existen para este usuario
        # Muestra las tareas pendientes con mayor antigüedad (priorización)
        if usuario in pickings_por_usuario and pickings_por_usuario[usuario]:
            usuario_data["top_5_pickings_antiguos"] = pickings_por_usuario[usuario]

        # Agregar top 3 incidencias OF si existen para este usuario
        # Muestra las OF con faltantes más críticas (más días sin avance)
        if (
            usuario in incidencias_of_por_usuario
            and incidencias_of_por_usuario[usuario]
        ):
            incidencias_ordenadas = sorted(
                incidencias_of_por_usuario[usuario],
                key=lambda x: x.get("dias_sin_avance", 0),
                reverse=True,
            )
            # Seleccionar top 3 y extraer solo descripción + link
            usuario_data["top_3_incidencias_of"] = [
                {"descripcion": inc["descripcion"], "link": inc.get("link", "")}
                for inc in incidencias_ordenadas[:3]
            ]

        # Agregar top 3 incidencias OC si existen para este usuario
        # Muestra las OC atrasadas más críticas (más días de retraso)
        if (
            usuario in incidencias_oc_por_usuario
            and incidencias_oc_por_usuario[usuario]
        ):
            incidencias_ordenadas = sorted(
                incidencias_oc_por_usuario[usuario],
                key=lambda x: x.get("dias_sin_avance", 0),
                reverse=True,
            )
            # Seleccionar top 3 y extraer solo descripción + link
            usuario_data["top_3_incidencias_oc"] = [
                {"descripcion": inc["descripcion"], "link": inc.get("link", "")}
                for inc in incidencias_ordenadas[:3]
            ]

        # Agregar usuario completo a lista final
        usuarios.append(usuario_data)

    # Facilita lectura y búsqueda en JSON de salida
    usuarios.sort(key=lambda u: u["nombre"])

    # ===========================
    # ESTRUCTURA JSON FINAL DEL REPORTE
    # Formato: JSON serializable para APIs/webhooks
    # ===========================
    reporte = {
        # METADATOS DEL REPORTE
        "fecha_reporte": hoy.strftime("%d/%m/%Y"),
        "periodo_dias": "30 días",
        "titulo": "Reporte de Almacén",
        # HEALTH SCORE (0-100)
        # Indicador único de salud del almacén con interpretación cualitativa
        "health_score": {
            "valor": health_score,  # Valor numérico 0-100
            "interpretacion": interpretacion,  # Excelente/Aceptable/Atención/Crítico
            # JUSTIFICACIÓN PONDERADA
            "justificacion_ponderada": {
                # Componente 1: Flujo Operativo (40% del Health Score)
                "flujo_operativo_40pct": {
                    "tasa_completado_pickings_pct": round(tasa_completado, 1),
                    "desc_completado": f"{round(tasa_completado, 1)}% pickings completados vs creados (30d)",
                    "tasa_cierre_of_pct": round(tasa_cierre_of, 1),
                    "desc_cierre_of": f"{round(tasa_cierre_of, 1)}% órdenes de fabricación cerradas",
                    "tasa_efectividad_pct": round(tasa_efectividad, 1),
                    "desc_efectividad": f"{round(tasa_efectividad, 1)}% efectividad ({pickings_cancelados_30d} cancelados de {pickings_creados_30d})",
                    "descripcion": f"{round(tasa_completado, 1)}% completados, {round(tasa_cierre_of, 1)}% OF cerradas, {round(tasa_efectividad, 1)}% sin cancelaciones",
                },
                # Componente 2: Productividad (30% del Health Score)
                "productividad_30pct": {
                    "pickings_mismo_dia_pct": round(porc_picks_rapidos, 1),
                    "desc_mismo_dia": f"{round(porc_picks_rapidos, 1)}% picks mismo día ({picks_mismo_dia} de {len(picks)})",
                    "of_activas_pct": round(porc_of_activas, 1),
                    "desc_of_activas": f"{round(porc_of_activas, 1)}% OF activamente en progreso",
                    "entregas_puntuales_pct": round(porc_entregas_puntuales, 1),
                    "desc_puntuales": f"{round(porc_entregas_puntuales, 1)}% entregas ±24h ({entregas_puntuales} de {len(picks)})",
                    "descripcion": f"{round(porc_picks_rapidos, 1)}% picks mismo día, {round(porc_of_activas, 1)}% OF activas, {round(porc_entregas_puntuales, 1)}% entregas ±24h",
                },
                # Componente 3: Reposición (20% del Health Score)
                "reposicion_20pct": {
                    "tasa_recepcion_oc_pct": round(tasa_recepcion_oc, 1),
                    "oc_dentro_sla_30d_pct": round(porc_oc_sla, 1),
                    "descripcion": f"{round(tasa_recepcion_oc, 1)}% OC recibidas, {round(porc_oc_sla, 1)}% OC dentro SLA 30 días",
                },
                # Componente 4: Calidad (10% del Health Score)
                "calidad_10pct": {
                    "productos_auditados_30d_pct": round(porc_auditados, 1),
                    "desc_auditados": f"{round(porc_auditados, 1)}% productos auditados en 30 días",
                    "exactitud_auditados_pct": round(porc_exactitud_auditados, 1),
                    "desc_exactitud": f"{round(porc_exactitud_auditados, 1)}% exactitud ±10% ({productos_exactos} de {len(quants_auditados)})",
                    "descripcion": f"{round(porc_auditados, 1)}% productos auditados (30d), {round(porc_exactitud_auditados, 1)}% exactitud ±10%",
                },
            },
        },
        # MÉTRICAS CLAVE
        # Porcentajes principales del almacén (resumen ejecutivo)
        "metricas_clave": {
            "tasa_completado_pickings_pct": round(tasa_completado, 1),
            "tasa_cierre_of_pct": round(tasa_cierre_of, 1),
            "tasa_efectividad_pct": round(tasa_efectividad, 1),
            "pickings_mismo_dia_pct": round(porc_picks_rapidos, 1),
            "of_activas_pct": round(porc_of_activas, 1),
            "entregas_puntuales_pct": round(porc_entregas_puntuales, 1),
            "tasa_recepcion_oc_pct": round(tasa_recepcion_oc, 1),
            "oc_dentro_sla_pct": round(porc_oc_sla, 1),
            "productos_auditados_30d_pct": round(porc_auditados, 1),
            "exactitud_auditados_pct": round(porc_exactitud_auditados, 1),
        },
        "top_10_incidencias_criticas": top_10_incidencias,
        "usuarios": usuarios,
        "kpis_agregados": {
            "pickings_completados_30d": pickings_completados_30d,
            "pickings_creados_30d": pickings_creados_30d,
            "pickings_cancelados": pickings_cancelados_30d,
            "pickings_mismo_dia": picks_mismo_dia,
            "entregas_puntuales_24h": entregas_puntuales,
            "total_entregas": len(picks),
            "of_completadas_30d": of_completadas,
            "of_creadas_30d": of_creadas,
            "of_en_progreso": of_en_progreso,
            "of_abiertas": of_abiertas,
            "oc_recibidas_30d": oc_recibidas,
            "oc_creadas_30d": oc_creadas_total,
            "productos_auditados_30d": productos_auditados_30d,
            "productos_totales": productos_totales,
            "productos_exactos_auditados": productos_exactos,
        },
    }

    return {"mensaje": json.dumps(reporte, ensure_ascii=False)}
