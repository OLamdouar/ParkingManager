"""Publication des événements dans Redis Streams.

Un stream garde chaque événement jusqu'à ce qu'un service l'ait traité, même si ce service
est arrêté au moment de la publication (contrairement à Pub/Sub).
"""
import json
from typing import Optional

import redis

from src import config

_redis_client: Optional[redis.Redis] = None


def get_redis() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis.from_url(
            config.REDIS_URL, socket_connect_timeout=1, socket_timeout=2
        )
    return _redis_client


def publish(events: list[dict]) -> None:
    """Ajoute les événements au stream, dans l'ordre : tous, ou aucun si Redis est indisponible."""
    with get_redis().pipeline(transaction=True) as pipe:
        for event in events:
            pipe.xadd(config.EVENT_STREAM, {"payload": json.dumps(event)})
        pipe.execute()
