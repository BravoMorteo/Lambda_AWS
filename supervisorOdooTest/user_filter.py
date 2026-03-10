import json

def apply_user_exclusion_filter(result, params):
    """
    Filtra el reporte EXCLUYENDO uno o varios usuarios enviados en params.
    """

    # Normalizar params
    if isinstance(params, str):
        try:
            params = json.loads(params)
        except:
            params = {}

    if not isinstance(params, dict):
        params = {}

    usuarios_param = params.get("usuario")

    # Si no viene nada → no excluye a nadie → regresa igual
    if not usuarios_param:
        return result

    # Normalizar: puede ser string o lista
    if isinstance(usuarios_param, str):
        # lo convertimos en lista de un elemento
        usuarios_a_excluir = [usuarios_param.strip().lower()]
    elif isinstance(usuarios_param, list):
        # lista de strings, normalizadas
        usuarios_a_excluir = [
            str(u).strip().lower()
            for u in usuarios_param
            if isinstance(u, str) and u.strip()
        ]
    else:
        return result

    # Si después de normalizar no quedó nadie → no excluye
    if not usuarios_a_excluir:
        return result

    # Extraer reporte desde result["mensaje"]
    if isinstance(result, dict) and "mensaje" in result:
        try:
            reporte = json.loads(result["mensaje"])
        except:
            reporte = {}
    else:
        reporte = result

    # Estructura inválida → regresar result intacto
    if not isinstance(reporte, dict) or "usuarios" not in reporte:
        return result

    # FILTRO: excluir usuarios
    reporte["usuarios"] = [
        u for u in reporte["usuarios"]
        if u.get("nombre", "").strip().lower() not in usuarios_a_excluir
    ]

    # Regresar en el mismo formato que tu función original
    return {
        "mensaje": json.dumps(reporte, ensure_ascii=False)
    }
