#!/usr/bin/env python3
"""
Sistema de gestión de Opt-In para WhatsApp Business.

Este script ayuda a cumplir con el requisito obligatorio de opt-in de WhatsApp:
1. Genera links Click-to-Chat
2. Genera QR codes
3. Guarda registros de opt-in
4. Verifica antes de enviar mensajes

IMPORTANTE: WhatsApp REQUIERE opt-in. Este script NO lo evita,
pero FACILITA el proceso para tus usuarios.
"""

import os
import json
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# Configuración
WHATSAPP_NUMBER = "+17866400795"  # Tu número de WhatsApp Business
OPTIN_DB_FILE = "optin_database.json"


class OptInManager:
    """Gestor de opt-ins de WhatsApp"""

    def __init__(self):
        self.db_file = Path(OPTIN_DB_FILE)
        self.load_database()

    def load_database(self):
        """Carga la base de datos de opt-ins"""
        if self.db_file.exists():
            with open(self.db_file, "r") as f:
                self.database = json.load(f)
        else:
            self.database = {"opt_ins": {}}
            self.save_database()

    def save_database(self):
        """Guarda la base de datos"""
        with open(self.db_file, "w") as f:
            json.dump(self.database, f, indent=2)

    def register_optin(self, phone_number, method="manual", metadata=None):
        """
        Registra un opt-in de usuario.

        Args:
            phone_number: Número del usuario (formato: +52951297806)
            method: Método de opt-in (web, qr, chat, manual)
            metadata: Información adicional (dict)
        """
        self.database["opt_ins"][phone_number] = {
            "phone": phone_number,
            "optin_date": datetime.now().isoformat(),
            "method": method,
            "metadata": metadata or {},
            "active": True,
        }
        self.save_database()
        print(f"✅ Opt-in registrado: {phone_number} (método: {method})")

    def has_optin(self, phone_number):
        """Verifica si un número tiene opt-in activo"""
        optin = self.database["opt_ins"].get(phone_number)
        return optin and optin.get("active", False)

    def revoke_optin(self, phone_number):
        """Revoca un opt-in (usuario hizo opt-out)"""
        if phone_number in self.database["opt_ins"]:
            self.database["opt_ins"][phone_number]["active"] = False
            self.database["opt_ins"][phone_number][
                "optout_date"
            ] = datetime.now().isoformat()
            self.save_database()
            print(f"🚫 Opt-in revocado: {phone_number}")

    def list_optins(self, active_only=True):
        """Lista todos los opt-ins"""
        optins = self.database["opt_ins"].values()
        if active_only:
            optins = [o for o in optins if o.get("active", False)]
        return list(optins)

    def generate_clicktochat(self, message="Hola, quiero más información"):
        """
        Genera un link Click-to-Chat.

        Cuando el usuario hace clic:
        1. Abre WhatsApp con mensaje pre-escrito
        2. Usuario envía el mensaje
        3. ¡Opt-in automático completado!

        Returns:
            str: URL de Click-to-Chat
        """
        # Limpiar número (sin + y sin espacios)
        clean_number = WHATSAPP_NUMBER.replace("+", "").replace(" ", "")

        # Codificar mensaje para URL
        import urllib.parse

        encoded_message = urllib.parse.quote(message)

        link = f"https://wa.me/{clean_number}?text={encoded_message}"

        print(f"\n📱 LINK CLICK-TO-CHAT GENERADO:")
        print(f"   {link}")
        print(f"\n   Comparte este link en:")
        print(f"   - Tu sitio web")
        print(f"   - Correos electrónicos")
        print(f"   - Redes sociales")
        print(f"   - SMS")
        print(f"\n   Cuando el usuario haga clic y envíe el mensaje,")
        print(f"   habrá completado el opt-in automáticamente.\n")

        return link

    def generate_qr_code(self, message="Hola", filename="whatsapp_qr.png"):
        """
        Genera un código QR para WhatsApp.

        Requiere: pip install qrcode[pil]

        Args:
            message: Mensaje pre-escrito
            filename: Nombre del archivo PNG
        """
        try:
            import qrcode
        except ImportError:
            print("❌ Instala qrcode: pip install qrcode[pil]")
            return None

        link = self.generate_clicktochat(message)

        # Generar QR
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_L,
            box_size=10,
            border=4,
        )
        qr.add_data(link)
        qr.make(fit=True)

        img = qr.make_image(fill_color="black", back_color="white")
        img.save(filename)

        print(f"📷 QR Code guardado en: {filename}")
        print(f"   Coloca este QR en:")
        print(f"   - Tu negocio físico")
        print(f"   - Tarjetas de presentación")
        print(f"   - Folletos")
        print(f"   - Material promocional\n")

        return filename

    def generate_optin_form_html(self, filename="optin_form.html"):
        """Genera un formulario HTML de opt-in"""
        html = f"""<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Suscríbete a WhatsApp</title>
    <style>
        body {{
            font-family: Arial, sans-serif;
            max-width: 500px;
            margin: 50px auto;
            padding: 20px;
            background: #f0f0f0;
        }}
        .form-container {{
            background: white;
            padding: 30px;
            border-radius: 10px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
        }}
        h2 {{
            color: #25D366;
            text-align: center;
        }}
        input {{
            width: 100%;
            padding: 12px;
            margin: 10px 0;
            border: 1px solid #ddd;
            border-radius: 5px;
            box-sizing: border-box;
        }}
        .checkbox-container {{
            margin: 20px 0;
        }}
        button {{
            width: 100%;
            padding: 15px;
            background: #25D366;
            color: white;
            border: none;
            border-radius: 5px;
            font-size: 16px;
            cursor: pointer;
            font-weight: bold;
        }}
        button:hover {{
            background: #1fa855;
        }}
        .whatsapp-icon {{
            text-align: center;
            font-size: 60px;
        }}
    </style>
</head>
<body>
    <div class="form-container">
        <div class="whatsapp-icon">💬</div>
        <h2>Recibe actualizaciones por WhatsApp</h2>
        <p>Suscríbete para recibir notificaciones importantes</p>
        
        <form id="optinForm">
            <input type="text" id="name" placeholder="Tu nombre" required>
            <input type="tel" id="phone" placeholder="+52 951 234 5678" required>
            <input type="email" id="email" placeholder="tu@email.com" required>
            
            <div class="checkbox-container">
                <label>
                    <input type="checkbox" id="consent" required>
                    Acepto recibir mensajes de WhatsApp con información relevante.
                    Puedo cancelar en cualquier momento enviando "STOP".
                </label>
            </div>
            
            <button type="submit">Suscribirme por WhatsApp</button>
        </form>
    </div>
    
    <script>
        document.getElementById('optinForm').addEventListener('submit', function(e) {{
            e.preventDefault();
            
            const name = document.getElementById('name').value;
            const phone = document.getElementById('phone').value;
            const email = document.getElementById('email').value;
            
            // Aquí guardarías en tu backend
            console.log('Opt-in:', {{ name, phone, email }});
            
            // Redirigir a WhatsApp para completar opt-in
            const message = encodeURIComponent(`Hola, soy ${{name}}. Quiero suscribirme.`);
            const whatsappLink = `https://wa.me/{WHATSAPP_NUMBER.replace("+", "")}?text=${{message}}`;
            
            alert('¡Perfecto! Ahora envía el mensaje en WhatsApp para completar tu suscripción.');
            window.open(whatsappLink, '_blank');
        }});
    </script>
</body>
</html>"""

        with open(filename, "w", encoding="utf-8") as f:
            f.write(html)

        print(f"📄 Formulario HTML generado: {filename}")
        print(f"   Integra este formulario en tu sitio web")
        print(f"   o ábrelo directamente en un navegador.\n")

        return filename


def main():
    """Menú interactivo"""
    manager = OptInManager()

    print("=" * 60)
    print("   GESTOR DE OPT-IN PARA WHATSAPP BUSINESS")
    print("=" * 60)
    print(f"\nNúmero de WhatsApp Business: {WHATSAPP_NUMBER}\n")

    while True:
        print("\n" + "─" * 60)
        print("OPCIONES:")
        print("─" * 60)
        print("1. 📱 Generar link Click-to-Chat")
        print("2. 📷 Generar QR Code")
        print("3. 📄 Generar formulario web HTML")
        print("4. ✅ Registrar opt-in manual")
        print("5. 📋 Ver lista de opt-ins")
        print("6. 🔍 Verificar si número tiene opt-in")
        print("7. 🚫 Revocar opt-in")
        print("8. 🚪 Salir")
        print("─" * 60)

        choice = input("\nElige opción (1-8): ").strip()

        if choice == "1":
            message = input("Mensaje pre-escrito (Enter para default): ").strip()
            if not message:
                message = "Hola, quiero información"
            manager.generate_clicktochat(message)

        elif choice == "2":
            try:
                message = input("Mensaje para QR (Enter para default): ").strip()
                if not message:
                    message = "Hola"
                manager.generate_qr_code(message)
            except Exception as e:
                print(f"❌ Error: {e}")

        elif choice == "3":
            manager.generate_optin_form_html()

        elif choice == "4":
            phone = input("Número (ej: +52951297806): ").strip()
            method = input("Método (web/qr/chat/manual): ").strip() or "manual"
            manager.register_optin(phone, method)

        elif choice == "5":
            optins = manager.list_optins()
            print(f"\n📋 OPT-INS ACTIVOS ({len(optins)}):")
            for optin in optins:
                print(
                    f"   • {optin['phone']} - {optin['optin_date'][:10]} ({optin['method']})"
                )

        elif choice == "6":
            phone = input("Número a verificar: ").strip()
            if manager.has_optin(phone):
                print(f"✅ {phone} SÍ tiene opt-in activo")
            else:
                print(f"❌ {phone} NO tiene opt-in")

        elif choice == "7":
            phone = input("Número a revocar: ").strip()
            manager.revoke_optin(phone)

        elif choice == "8":
            print("\n👋 ¡Hasta luego!\n")
            break

        else:
            print("❌ Opción inválida")


if __name__ == "__main__":
    main()
