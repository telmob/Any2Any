"""Ce que le build Anytwo de destination sait faire, lu dans son contrat.

L'API locale d'Anytwo est versionnée avec l'application de bureau : une
route présente sur un build répond 404 sur un autre. Deviner, c'est écrire
la moitié d'un espace puis s'arrêter. Les capacités dont dépend le miroir
de types sont donc lues une seule fois dans `GET /v1/openapi.json`, et
mises en cache par port.

Trois réponses, jamais deux : `True` la route existe, `False` le contrat
est lisible et ne l'annonce pas, `None` le contrat lui-même est
indisponible. Sur `None` l'appelant tente la route et retombe sur le
comportement historique si elle manque : aucun import ne doit échouer
parce que la destination est plus ancienne que le code.
"""
from __future__ import annotations

import re

from api_clients import APIError, local_get

CONTRACT_TIMEOUT = 8

# Capacité nommée -> (méthode, gabarit de route sans ses noms de paramètres).
CAPABILITIES = {
    'types_list': ('get', '/spaces/{}/types'),
    'types_create': ('post', '/spaces/{}/types'),
    'type_read': ('get', '/spaces/{}/types/{}'),
    'type_patch': ('patch', '/spaces/{}/types/{}'),
    'type_properties': ('get', '/spaces/{}/types/{}/properties'),
    'type_property_create': ('post', '/spaces/{}/types/{}/properties'),
}

_CACHE: dict = {}


def route_shape(path) -> str:
    """`/v1/spaces/{spaceId}/types` et `/spaces/{sid}/types` ont la même forme."""
    text = re.sub(r'\{[^{}]*\}', '{}', str(path or '')).rstrip('/')
    for prefix in ('/api/v1', '/v1'):
        if text.startswith(prefix):
            text = text[len(prefix):]
            break
    return text or '/'


def contract(api, *, refresh=False) -> dict:
    """Routes annoncées par la destination, par forme de gabarit."""
    port = int(getattr(api, 'port', 0) or 0)
    if not refresh and port in _CACHE:
        return _CACHE[port]
    routes: dict = {}
    detail = ''
    try:
        document = local_get(port, '/v1/openapi.json', timeout=CONTRACT_TIMEOUT)
        paths = document.get('paths') if isinstance(document, dict) else None
        if isinstance(paths, dict):
            for path, operations in paths.items():
                if isinstance(operations, dict):
                    routes.setdefault(route_shape(path), set()).update(
                        str(method).lower() for method in operations)
            if not routes:
                detail = 'Contrat local sans aucune route'
        else:
            detail = 'Contrat local sans section « paths »'
    except APIError as exc:
        detail = str(exc)
    except (TypeError, ValueError) as exc:
        detail = 'Contrat local illisible : ' + str(exc)
    result = {'routes': routes, 'detail': detail, 'available': bool(routes)}
    _CACHE[port] = result
    return result


def supports(api, capability):
    """True / False / None (contrat indisponible) pour une capacité nommée."""
    method, shape = CAPABILITIES[capability]
    data = contract(api)
    if not data['available']:
        return None
    return method in data['routes'].get(shape, set())


def reset(api=None):
    """Vider le cache : un test ou un changement de port n'hérite de rien."""
    if api is None:
        _CACHE.clear()
    else:
        _CACHE.pop(int(getattr(api, 'port', 0) or 0), None)
