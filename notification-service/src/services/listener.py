"""Écoute des événements Redis (Pub/Sub) dans un thread d'arrière-plan."""
import logging
import threading
from typing import Callable

import redis
from sqlalchemy.exc import SQLAlchemyError

from src import config
from src.services.notifications import handle_event

logger = logging.getLogger("notification")


def make_client() -> redis.Redis:
    return redis.Redis.from_url(
        config.REDIS_URL, decode_responses=True, socket_connect_timeout=2
    )


def listen_forever(
    stop_event: threading.Event,
    client_factory: Callable[[], redis.Redis] = make_client,
) -> None:
    """Écoute Redis en continu et se reconnecte si Redis disparaît."""
    while not stop_event.is_set():
        try:
            client = client_factory()
            pubsub = client.pubsub(ignore_subscribe_messages=True)
            pubsub.psubscribe(config.EVENT_PATTERN)
            logger.info("Abonné aux événements %s sur %s", config.EVENT_PATTERN, config.REDIS_URL)
            while not stop_event.is_set():
                message = pubsub.get_message(timeout=1.0)
                if message and message.get("type") == "pmessage":
                    try:
                        handle_event(message["channel"], message["data"])
                    except SQLAlchemyError as exc:
                        # L'écoute doit continuer même si la base est indisponible
                        logger.error("Événement perdu, non enregistré : %s", exc)
        except redis.RedisError as exc:
            logger.warning(
                "Redis indisponible (%s), nouvelle tentative dans %ss",
                exc,
                config.RECONNECT_DELAY,
            )
            stop_event.wait(config.RECONNECT_DELAY)
