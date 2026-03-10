#!/usr/bin/env python3
"""
Verificación detallada de filtros para Alexis y Carlos
"""

import json
import sys
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import odoo_connect

TZ = ZoneInfo("America/Mexico_City")


def verify_users():
    """
    Verifica filtros específicos para Alexis y Carlos
    """
    print("=" * 80)
    print("🔍 VERIFICACIÓN DETALLADA: Alexis Camacho y Carlos Ramirez")
    print("=" * 80)

    # Conectar a Odoo
    environment = "prod"
    odoo_connection = odoo_connect.setup_odoo_connection(environment)
    print(f"✅ Conectado a: {odoo_connection['db']}\n")

    db = odoo_connection["db"]
    uid = odoo_connection["uid"]
    password = odoo_connection["password"]
    models = odoo_connection["models"]

    # Fecha de referencia (igual que el reporte)
    today = datetime.now(TZ)
    fecha_inicio = today - timedelta(days=30)
    fecha_inicio_str = fecha_inicio.strftime("%Y-%m-%d 00:00:00")

    print(f"📅 Hoy: {today.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"📅 Fecha inicio (30 días atrás): {fecha_inicio_str}")
    print(
        f"📅 Rango: {fecha_inicio.strftime('%d/%m/%Y')} - {today.strftime('%d/%m/%Y')}\n"
    )

    # Helper para search_read
    def sr(model, domain, fields, limit=0, order=None):
        args = [domain]
        kwargs = {"fields": fields}
        if limit:
            kwargs["limit"] = limit
        if order:
            kwargs["order"] = order
        return models.execute_kw(db, uid, password, model, "search_read", args, kwargs)

    rep_fields = [
        "id",
        "name",
        "user_id",
        "state",
        "create_date",
        "write_date",
        "sale_order_id",
    ]

    # Usuarios objetivo
    target_users = ["Alexis Camacho", "Carlos Ramirez"]

    for target_user in target_users:
        print("=" * 80)
        print(f"👤 {target_user}")
        print("=" * 80)

        # PRUEBA 1: Filtro exacto del reporte
        print("\n📋 PRUEBA 1: Filtro EXACTO del reporte")
        print(
            f"   Domain: [('state', 'not in', ['done', 'cancel']), ('create_date', '>=', '{fecha_inicio_str}')]"
        )

        domain1 = [
            ("state", "not in", ["done", "cancel"]),
            ("create_date", ">=", fecha_inicio_str),
        ]

        repairs1 = sr("repair.order", domain1, rep_fields, order="create_date desc")

        # Filtrar por usuario en Python
        user_repairs1 = [
            r for r in repairs1 if r.get("user_id") and r["user_id"][1] == target_user
        ]

        print(f"   ✅ Total encontradas: {len(user_repairs1)}")

        # PRUEBA 2: Agregando filtro de user_id en el domain
        print("\n📋 PRUEBA 2: Con user_id en el filtro de Odoo")

        # Primero buscar el ID del usuario
        user_search = models.execute_kw(
            db,
            uid,
            password,
            "res.users",
            "search_read",
            [[("name", "=", target_user)]],
            {"fields": ["id", "name"]},
        )

        if user_search:
            user_id = user_search[0]["id"]
            print(f"   User ID: {user_id}")

            domain2 = [
                ("state", "not in", ["done", "cancel"]),
                ("create_date", ">=", fecha_inicio_str),
                ("user_id", "=", user_id),
            ]

            repairs2 = sr("repair.order", domain2, rep_fields, order="create_date desc")
            print(f"   ✅ Total encontradas: {len(repairs2)}")

        # PRUEBA 3: Verificar estados exactos
        print("\n📋 PRUEBA 3: Análisis de estados")
        print(f"   Estados encontrados en las {len(user_repairs1)} reparaciones:")

        states_count = {}

        for r in user_repairs1:
            state = r.get("state", "unknown")
            states_count[state] = states_count.get(state, 0) + 1

        for state, count in sorted(states_count.items()):
            print(
                f"      • {state}: {count}"
            )  # PRUEBA 4: Mostrar las primeras 10 reparaciones
        print(f"\n📋 PRUEBA 4: Primeras 10 reparaciones (ordenadas por fecha creación)")
        print(
            f"   {'ID':<8} {'Estado':<15} {'Creada':<20} {'Activa':<8} {'Con Venta':<10}"
        )
        print(f"   {'-'*75}")

        for r in user_repairs1[:10]:
            rid = r.get("id")
            state = r.get("state", "N/A")
            create = r.get("create_date", "N/A")[:16]
            active = "Sí" if r.get("active", True) else "No"
            with_sale = "Sí" if r.get("sale_order_id") else "No"

            print(f"   {rid:<8} {state:<15} {create:<20} {active:<8} {with_sale:<10}")

        # PRUEBA 5: Buscar posibles duplicados o registros archivados
        print(f"\n📋 PRUEBA 5: Verificar registros archivados (active=False)")

        domain_archived = [
            ("state", "not in", ["done", "cancel"]),
            ("create_date", ">=", fecha_inicio_str),
            ("active", "=", False),
        ]

        repairs_archived = sr("repair.order", domain_archived, rep_fields)
        user_archived = [
            r
            for r in repairs_archived
            if r.get("user_id") and r["user_id"][1] == target_user
        ]

        print(f"   Reparaciones archivadas (active=False): {len(user_archived)}")

        if user_archived:
            print(f"   IDs archivados: {[r['id'] for r in user_archived[:5]]}")

        print("\n")

    # COMPARACIÓN FINAL
    print("=" * 80)
    print("📊 RESUMEN DE COMPARACIÓN")
    print("=" * 80)
    print(
        f"\n{'Usuario':<25} {'Interfaz Odoo':<15} {'Función reporte':<15} {'Diferencia'}"
    )
    print(f"{'-'*75}")
    print(f"{'Alexis Camacho':<25} {'31':<15} {'35':<15} {'+4'}")
    print(f"{'Carlos Ramirez':<25} {'7':<15} {'20':<15} {'+13'}")
    print()

    print("💡 Posibles causas de discrepancia:")
    print("   1. Registros archivados (active=False) que la interfaz no muestra")
    print("   2. Diferencia en zona horaria al comparar create_date")
    print("   3. Permisos diferentes entre usuario interfaz y usuario API")
    print(
        "   4. Filtros adicionales en la interfaz (ej: contexto, dominio por defecto)"
    )
    print()


if __name__ == "__main__":
    import os

    os.environ["ENVIRONMENT"] = "prod"
    os.environ["ODOO_URL"] = "https://pegasuscontrol.odoo.com"
    os.environ["ODOO_DB"] = "pegasuscontrol-pegasuscontrol-10820611"
    os.environ["ODOO_USER"] = "laria@pegasus.com.mx"
    os.environ["ODOO_PASSWORD"] = "Pegasus2024."

    verify_users()
