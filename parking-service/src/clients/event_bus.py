"""Publication des événements sur Redis (un canal par type d'événement)."""
import json
import logging
from datetime import datetime, timezone
from typing import Optional

import redis

from src import config

logger = logging.getLogger("parking")

EVENT_RESERVATION_CREATED = "reservation.created"
EVENT_RESERVATION_CANCELLED = "reservation.cancelled"

_redis_client: Optional[redis.Redis] = None


def get_redis() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.Redis.from_url(
            config.REDIS_URL, socket_connect_timeout=1, socket_timeout=1
        )
    return _redis_client


def publish_event(event_type: str, data: dict) -> None:
    """Publie un événement sur Redis (canal = type de l'événement).

    Si Redis est indisponible, on journalise l'erreur mais on ne fait pas échouer
    la réservation : le service Parkings doit continuer à fonctionner sans les
    notifications.
    """
    payload = {
        "event": event_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        **data,
    }
    try:
        receivers = get_redis().publish(event_type, json.dumps(payload))
        logger.info("Événement %s publié (%s abonné(s))", event_type, receivers)
    except redis.RedisError as exc:
        logger.warning("Événement %s non publié (Redis indisponible) : %s", event_type, exc)
