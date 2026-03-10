#!/usr/bin/env python3
"""
Odoo Connect - Módulo centralizado para conexión y autenticación con Odoo
Usado por todos los módulos de recursos (manufacture, tickets, leads, etc.)
"""

import os
import xmlrpc.client

def setup_odoo_connection(environment="prod"):
    """
    Configuración y autenticación centralizada con Odoo
    Usado por todos los módulos del sistema
    """
    try:
        # Cargar credenciales desde archivo .env
        load_environment_variables()
        environment = os.environ.get('ENVIRONMENT')
        if environment == "prod":
            # Obtener credenciales del .env (sin valores por defecto)
            url = os.environ.get('ODOO_URL')
            db = os.environ.get('ODOO_DB') 
        else:
            url = os.environ.get('ODOO_URL_DEV')
            db = os.environ.get('ODOO_DB_DEV') 

        # Validar que todas las credenciales estén presentes
        username = os.environ.get('ODOO_USER')
        password = os.environ.get('ODOO_PASSWORD')
        required_vars = {
            'ODOO_URL': url,
            'ODOO_DB': db,
            'ODOO_USER': username,
            'ODOO_PASSWORD': password
        }
        
        missing_vars = [var for var, value in required_vars.items() if not value]
        if missing_vars:
            raise Exception(f"Variables de entorno faltantes en .env: {', '.join(missing_vars)}")
        
        # Configurar timeout
        transport = xmlrpc.client.Transport()
        transport.timeout = 30
        
        # Autenticar
        common = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/common", transport=transport)
        uid = common.authenticate(db, username, password, {})
        
        if not uid:
            raise Exception("Autenticación fallida con Odoo")
        
        models = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/object", transport=transport)
        
        return {
            'url': url,
            'db': db,
            'uid': uid,
            'password': password,
            'models': models
        }
        
    except Exception as e:
        raise Exception(f"Error conectando a Odoo: {str(e)}")

def load_environment_variables():
    """
    Cargar variables de entorno desde archivo .env si existe
    """
    try:
        env_file = '.env'
        if os.path.exists(env_file):
            with open(env_file, 'r') as f:
                for line in f:
                    if '=' in line and not line.startswith('#'):
                        key, value = line.strip().split('=', 1)
                        os.environ[key] = value
    except Exception:
        pass

def get_odoo_config():
    """
    Obtener solo la configuración de Odoo sin establecer conexión
    Útil para validaciones o configuraciones
    """
    try:
        load_environment_variables()
        
        config = {
            'url': os.environ.get('ODOO_URL'),
            'db': os.environ.get('ODOO_DB'),
            'user': os.environ.get('ODOO_USER'),
            'password': os.environ.get('ODOO_PASSWORD')
        }
        
        missing = [k for k, v in config.items() if not v]
        if missing:
            raise Exception(f"Configuración Odoo incompleta: {missing}")
            
        return config
        
    except Exception as e:
        raise Exception(f"Error obteniendo configuración Odoo: {str(e)}")


    """
    Función de prueba para validar la conexión
    """
    try:
        connection = setup_odoo_connection()
        
        # Hacer una consulta simple para verificar
        result = connection['models'].execute_kw(
            connection['db'], connection['uid'], connection['password'],
            'res.users', 'search_read',
            [[('id', '=', connection['uid'])]],
            {'fields': ['name', 'login'], 'limit': 1}
        )
        
        if result:
            user_info = result[0]
            return {
                'status': 'success',
                'message': f"Conexión exitosa como {user_info['name']} ({user_info['login']})",
                'user_id': connection['uid'],
                'user_name': user_info['name']
            }
        else:
            return {
                'status': 'error',
                'message': 'Conexión establecida pero no se pudo obtener información del usuario'
            }
            
    except Exception as e:
        return {
            'status': 'error',
            'message': f"Error en conexión: {str(e)}"
        }