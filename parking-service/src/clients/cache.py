"""Cache des lectures dans Redis, pour soulager la base quand beaucoup de monde regarde.

Une valeur périmée n'est jamais servie : chaque valeur est rangée avec la version du parking au
moment de la lecture, et chaque modification change cette version. Une valeur calculée juste avant
une modification mais rangée juste après a donc l'ancienne version, et elle est ignorée.

Les réservations n'utilisent jamais le cache : elles vérifient toujours la base.
Cache arrêté : tout est lu dans la base. Seul risque, si une modification n'a pas pu lui être
signalée : une valeur en retard de CACHE_TTL secondes au plus.
"""
import logging
import time
import uuid
from typing import Callable, Optional

import redis
from fastapi import Response
from pydantic_core import to_json

from src import config

logger = logging.getLogger("parking")

ALL_PARKINGS = "all"  # la liste des parkings
VERSION_TTL = 3600

_client: Optional[redis.Redis] = None
_retry_at = 0.0  # après une panne, ne pas ralentir chaque requête en réessayant


def _run(action: Callable[[redis.Redis], object]) -> object:
    """Exécute une action sur le cache. Renvoie None s'il est désactivé ou en panne."""
    global _client, _retry_at
    if not config.CACHE_URL or time.monotonic() < _retry_at:
        return None
    if _client is None:
        _client = redis.Redis.from_url(
            config.CACHE_URL, socket_connect_timeout=0.3, socket_timeout=0.3
        )
    try:
        return action(_client)
    except redis.RedisError as exc:
        _retry_at = time.monotonic() + config.CACHE_RETRY_DELAY
        logger.warning("Cache injoignable, lecture dans la base : %s", exc)
        return None


def cached(scope: int | str, name: str, load: Callable[[], object]) -> Response:
    """Réponse JSON de `load`, prise dans le cache si possible.

    `scope` : l'identifiant du parking, ou ALL_PARKINGS. `name` : la lecture et ses paramètres.
    """
    version_key, key = f"version:{scope}", f"value:{scope}:{name}"
    found = _run(lambda client: client.mget(version_key, key))
    version = (found and found[0]) or b"0"
    if found and found[1]:
        value_version, _, body = found[1].partition(b"|")
        if value_version == version:
            return Response(body, media_type="application/json")
    body = to_json(load())  # une erreur (404...) n'est pas mise en cache
    if found:
        _run(lambda client: client.set(key, version + b"|" + body, ex=config.CACHE_TTL))
    return Response(body, media_type="application/json")


def changed(*scopes: int | str) -> None:
    """À appeler après chaque modification enregistrée : les valeurs déjà rangées ne servent plus."""

    def renew(client: redis.Redis) -> None:
        with client.pipeline(transaction=False) as pipe:
            for scope in scopes:
                pipe.set(f"version:{scope}", uuid.uuid4().hex, ex=VERSION_TTL)
            pipe.execute()

    _run(renew)
