"""Lecture des événements dans Redis Streams, avec un groupe de consommateurs.

Redis partage les événements entre les pods du groupe : chacun n'est traité que par un seul pod.
Un événement reste « en attente » jusqu'à sa confirmation (XACK) :
  - traitement impossible (base arrêtée) : le même pod réessaie ;
  - pod arrêté avant d'avoir confirmé : un autre pod reprend l'événement après CLAIM_IDLE_MS.
Un événement peut donc être traité deux fois : le traitement doit le supporter.
"""
import logging
import socket
import threading
import time
from typing import Callable

import redis
from sqlalchemy.exc import SQLAlchemyError

from src import config

logger = logging.getLogger("notification")

BATCH_SIZE = 50
CLAIM_INTERVAL = 10  # secondes entre deux recherches d'événements abandonnés


def make_client() -> redis.Redis:
    # socket_timeout : plus long que BLOCK_MS, sinon une simple attente serait vue comme une panne
    return redis.Redis.from_url(
        config.REDIS_URL, decode_responses=True, socket_connect_timeout=2, socket_timeout=5
    )


def consume_forever(
    stop_event: threading.Event,
    handler: Callable[[list[str]], object],
    client_factory: Callable[[], redis.Redis] = make_client,
) -> None:
    """Traite les événements en continu ; continue après une panne de Redis ou de la base."""
    while not stop_event.is_set():
        try:
            client = client_factory()
            _create_group(client)
            logger.info("Lecture du stream %s", config.EVENT_SOURCE_STREAM)
            _consume(stop_event, handler, client)
        except redis.RedisError as exc:
            logger.warning(
                "Redis indisponible (%s), nouvelle tentative dans %ss", exc, config.RECONNECT_DELAY
            )
            stop_event.wait(config.RECONNECT_DELAY)
        except SQLAlchemyError as exc:
            logger.error(
                "Événement non traité, nouvelle tentative dans %ss : %s", config.RECONNECT_DELAY, exc
            )
            stop_event.wait(config.RECONNECT_DELAY)


def _create_group(client: redis.Redis) -> None:
    try:
        # id="0" : le groupe commence par les événements publiés avant sa création
        client.xgroup_create(
            config.EVENT_SOURCE_STREAM, config.CONSUMER_GROUP, id="0", mkstream=True
        )
    except redis.ResponseError as exc:
        if "BUSYGROUP" not in str(exc):  # BUSYGROUP : le groupe existe déjà
            raise


def _consume(
    stop_event: threading.Event, handler: Callable[[list[str]], object], client: redis.Redis
) -> None:
    stream, group = config.EVENT_SOURCE_STREAM, config.CONSUMER_GROUP
    consumer = socket.gethostname()  # nom du pod
    next_claim = 0.0
    unconfirmed = True
    while not stop_event.is_set():
        if time.monotonic() >= next_claim:
            client.xautoclaim(
                stream, group, consumer, min_idle_time=config.CLAIM_IDLE_MS, count=BATCH_SIZE
            )
            next_claim = time.monotonic() + CLAIM_INTERVAL
            unconfirmed = True
        # "0" : événements déjà reçus par ce pod mais pas confirmés ; ">" : nouveaux événements
        reply = client.xreadgroup(
            group,
            consumer,
            {stream: "0" if unconfirmed else ">"},
            count=BATCH_SIZE,
            block=None if unconfirmed else config.BLOCK_MS,
        )
        messages = reply[0][1] if reply else []
        if not messages:
            unconfirmed = False
            continue
        handler([fields.get("payload", "") for _, fields in messages if fields])
        # Un seul groupe lit ce stream : les événements traités peuvent être supprimés
        ids = [message_id for message_id, _ in messages]
        with client.pipeline(transaction=True) as pipe:
            pipe.xack(stream, group, *ids)
            pipe.xdel(stream, *ids)
            pipe.execute()
